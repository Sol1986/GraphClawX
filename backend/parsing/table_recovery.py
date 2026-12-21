
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import tempfile

from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from backend.acquisition.registry import DocumentRegistry

from backend.parsing.models import (
    CellShading,
    ExtractionMethod,
    ParsedDocument,
    ParsedTable,
    TableCell,
    TableQualityAssessment,
    TableQualityIssue,
    TableQualityStatus,
    utc_now,
)

from backend.parsing.storage import DocumentStorage

from backend.parsing.table_renderer import TableRenderer

from backend.parsing.table_validator import TableValidator


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_MAX_ATTEMPTS = 3

DEFAULT_CLAIM_TIMEOUT_SECONDS = 900


# ============================================================
# Recovery exceptions
# ============================================================


class TableRecoveryError(Exception):
    """Raised when a table recovery operation fails."""


# ============================================================
# Recovery statuses
# ============================================================


class RecoveryStatus(StrEnum):

    PENDING = "pending"

    IMAGE_READY = "image_ready"

    IN_PROGRESS = "in_progress"

    VALIDATING = "validating"

    RECOVERED = "recovered"

    RETRY_PENDING = "retry_pending"

    QUARANTINED = "quarantined"


# ============================================================
# Recovery request model
# ============================================================


class RecoveryRequest(BaseModel):

    recovery_id: str

    document_id: str

    content_hash: str

    table_id: str

    page_number: int | None = Field(
        default=None,
        ge=1,
    )

    status: RecoveryStatus

    attempt_count: int = Field(
        default=0,
        ge=0,
    )

    max_attempts: int = Field(
        default=DEFAULT_MAX_ATTEMPTS,
        ge=1,
    )

    image_path: str | None = None

    image_hash: str | None = None

    claim_token: str | None = None

    claim_expires_at: datetime | None = None

    last_error: str | None = None

    created_at: datetime

    updated_at: datetime

    completed_at: datetime | None = None

    result_json: str | None = None



class RecoveredCell(BaseModel):
    """A table cell reconstructed by OpenClaw vision."""

    row_index: int = Field(ge=0)
    column_index: int = Field(ge=0)

    raw_text: str | None = Field(
        default=None,
        max_length=10000,
    )

    row_span: int = Field(default=1, ge=1, le=500)
    column_span: int = Field(default=1, ge=1, le=100)

    is_column_header: bool = False
    is_row_header: bool = False

    shading: Literal[
        "shaded",
        "unshaded",
        "unknown",
    ] = "unknown"

    uncertain: bool = False


class RecoverySubmission(BaseModel):
    """Structured table reconstruction submitted by OpenClaw."""

    recovery_id: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    claim_token: str = Field(
        min_length=20,
        max_length=128,
    )

    title: str | None = Field(
        default=None,
        max_length=2000,
    )

    caption: str | None = Field(
        default=None,
        max_length=5000,
    )

    row_count: int = Field(ge=1, le=500)
    column_count: int = Field(ge=1, le=100)

    cells: list[RecoveredCell] = Field(
        min_length=1,
        max_length=50000,
    )

    footnotes: list[str] = Field(
        default_factory=list,
        max_length=100,
    )

    warnings: list[str] = Field(
        default_factory=list,
        max_length=100,
    )

# ============================================================
# Recovery manager
# ============================================================


class TableRecoveryManager:

    def __init__(
        self,
        registry: DocumentRegistry | None = None,
        storage: DocumentStorage | None = None,
        renderer: TableRenderer | None = None,
        validator: TableValidator | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        claim_timeout_seconds: int = (
            DEFAULT_CLAIM_TIMEOUT_SECONDS
        ),
    ) -> None:

        if max_attempts < 1:
            raise ValueError(
                "Maximum attempts must be at least 1"
            )

        if claim_timeout_seconds < 1:
            raise ValueError(
                "Claim timeout must be positive"
            )

        self.registry = (
            registry or DocumentRegistry()
        )

        self.storage = (
            storage or DocumentStorage()
        )

        self.renderer = (
            renderer or TableRenderer()
        )

        self.validator = (
            validator or TableValidator()
        )

        self.max_attempts = max_attempts

        self.claim_timeout_seconds = (
            claim_timeout_seconds
        )

        self.initialize()

    # ========================================================
    # Initialize persistent recovery queue
    # ========================================================

    def initialize(self) -> None:

        with self.registry.connection() as connection:

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS table_recoveries (
                    recovery_id TEXT PRIMARY KEY,

                    document_id TEXT NOT NULL,

                    content_hash TEXT NOT NULL,

                    table_id TEXT NOT NULL,

                    page_number INTEGER,

                    status TEXT NOT NULL,

                    attempt_count INTEGER NOT NULL DEFAULT 0,

                    max_attempts INTEGER NOT NULL DEFAULT 3,

                    image_path TEXT,

                    image_hash TEXT,

                    claim_token TEXT,

                    claim_expires_at TEXT,

                    last_error TEXT,

                    created_at TEXT NOT NULL,

                    updated_at TEXT NOT NULL,

                    completed_at TEXT,

                    result_json TEXT,

                    FOREIGN KEY (document_id)
                        REFERENCES documents(document_id),

                    UNIQUE (
                        document_id,
                        content_hash,
                        table_id
                    ),

                    CHECK (attempt_count >= 0),

                    CHECK (max_attempts >= 1),

                    CHECK (
                        page_number IS NULL
                        OR page_number >= 1
                    ),

                    CHECK (
                        status IN (
                            'pending',
                            'image_ready',
                            'in_progress',
                            'validating',
                            'recovered',
                            'retry_pending',
                            'quarantined'
                        )
                    )
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                    idx_table_recoveries_status
                ON table_recoveries(status)
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                    idx_table_recoveries_document
                ON table_recoveries(
                    document_id,
                    content_hash
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                    idx_table_recoveries_expiration
                ON table_recoveries(
                    claim_expires_at
                )
                """
            )

    # ========================================================
    # Stable recovery identifiers
    # ========================================================

    @staticmethod
    def generate_recovery_id(
        document_id: str,
        content_hash: str,
        table_id: str,
    ) -> str:

        identifier = json.dumps(
            [
                document_id,
                content_hash,
                table_id,
            ],
            separators=(",", ":"),
        )

        return hashlib.sha256(
            identifier.encode("utf-8")
        ).hexdigest()

    # ========================================================
    # Convert SQLite row into Pydantic model
    # ========================================================

    @staticmethod
    def _row_to_request(
        row: sqlite3.Row,
    ) -> RecoveryRequest:

        return RecoveryRequest.model_validate(
            dict(row)
        )

    # ========================================================
    # Retrieve individual recovery request
    # ========================================================

    def get_recovery(
        self,
        recovery_id: str,
    ) -> RecoveryRequest:

        with self.registry.connection() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM table_recoveries
                WHERE recovery_id = ?
                """,
                (recovery_id,),
            ).fetchone()

        if row is None:

            raise TableRecoveryError(
                f"Unknown recovery request: {recovery_id}"
            )

        return self._row_to_request(row)

    # ========================================================
    # Register defective tables
    # ========================================================

    def register_recoveries(
        self,
        parsed: ParsedDocument,
    ) -> dict:

        parsed = ParsedDocument.model_validate(
            parsed.model_dump()
        )

        registered_document = (
            self.registry.get_document(
                parsed.document.document_id
            )
        )

        if registered_document is None:

            raise TableRecoveryError(
                "Document is not registered"
            )

        if (
            registered_document.content_hash
            != parsed.content_hash
        ):

            raise TableRecoveryError(
                "Cannot register recoveries for "
                "an outdated document revision"
            )

        if not self.storage.exists(
            registered_document
        ):

            raise TableRecoveryError(
                "Parsed document must be saved "
                "before registering recoveries"
            )

        # Use the persisted version as the authoritative
        # source of recovery requests.

        parsed = self.storage.load(
            registered_document
        )

        created = 0

        existing = 0

        unsupported = []

        recovery_ids = []

        now = utc_now().isoformat()

        with self.registry.connection() as connection:

            connection.execute(
                "BEGIN IMMEDIATE"
            )

            for table in parsed.tables:

                if (
                    table.quality.status
                    != TableQualityStatus.RECOVERY_REQUIRED
                ):

                    continue

                pages = sorted({
                    reference.page_number
                    for reference in table.provenance
                    if reference.page_number is not None
                })

                # Initial recovery implementation handles
                # PDF tables with a single source page.

                if (
                    parsed.document.document_format.value
                    != "pdf"
                    or len(pages) != 1
                ):

                    unsupported.append({
                        "table_id": table.table_id,
                        "pages": pages,
                        "reason": (
                            "Single-page PDF recovery required"
                        ),
                    })

                    continue

                recovery_id = (
                    self.generate_recovery_id(
                        parsed.document.document_id,
                        parsed.content_hash,
                        table.table_id,
                    )
                )

                cursor = connection.execute(
                    """
                    INSERT INTO table_recoveries (
                        recovery_id,
                        document_id,
                        content_hash,
                        table_id,
                        page_number,
                        status,
                        attempt_count,
                        max_attempts,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    ON CONFLICT(
                        document_id,
                        content_hash,
                        table_id
                    )
                    DO NOTHING
                    """,
                    (
                        recovery_id,
                        parsed.document.document_id,
                        parsed.content_hash,
                        table.table_id,
                        pages[0],
                        RecoveryStatus.PENDING.value,
                        0,
                        self.max_attempts,
                        now,
                        now,
                    ),
                )

                if cursor.rowcount == 1:

                    created += 1

                else:

                    existing += 1

                recovery_ids.append(
                    recovery_id
                )

        return {
            "document_id": (
                parsed.document.document_id
            ),
            "content_hash": parsed.content_hash,
            "created": created,
            "existing": existing,
            "unsupported": unsupported,
            "recovery_ids": recovery_ids,
        }

    # ========================================================
    # List recovery requests
    # ========================================================

    def list_recoveries(
        self,
        status: RecoveryStatus | None = None,
        document_id: str | None = None,
        limit: int = 100,
    ) -> list[RecoveryRequest]:

        if not 1 <= limit <= 1000:

            raise ValueError(
                "Limit must be between 1 and 1000"
            )

        conditions = []

        parameters = []

        if status is not None:

            conditions.append("status = ?")

            parameters.append(
                status.value
            )

        if document_id is not None:

            conditions.append("document_id = ?")

            parameters.append(
                document_id
            )

        query = """
            SELECT *
            FROM table_recoveries
        """

        if conditions:

            query += (
                " WHERE "
                + " AND ".join(conditions)
            )

        query += """
            ORDER BY
                created_at ASC,
                page_number ASC,
                table_id ASC
            LIMIT ?
        """

        parameters.append(limit)

        with self.registry.connection() as connection:

            rows = connection.execute(
                query,
                parameters,
            ).fetchall()

        return [
            self._row_to_request(row)
            for row in rows
        ]

    # ========================================================
    # List pending work
    # ========================================================

    def list_pending(
        self,
        document_id: str | None = None,
        limit: int = 20,
    ) -> list[RecoveryRequest]:

        if not 1 <= limit <= 100:

            raise ValueError(
                "Limit must be between 1 and 100"
            )

        query = """
            SELECT r.*
            FROM table_recoveries AS r

            JOIN documents AS d
                ON d.document_id = r.document_id
                AND d.content_hash = r.content_hash

            WHERE r.status IN (?, ?, ?)

            AND r.attempt_count < r.max_attempts
        """

        parameters = [
            RecoveryStatus.PENDING.value,
            RecoveryStatus.IMAGE_READY.value,
            RecoveryStatus.RETRY_PENDING.value,
        ]

        if document_id is not None:

            query += """
                AND r.document_id = ?
            """

            parameters.append(
                document_id
            )

        query += """
            ORDER BY
                r.created_at ASC,
                r.page_number ASC,
                r.table_id ASC

            LIMIT ?
        """

        parameters.append(limit)

        with self.registry.connection() as connection:

            rows = connection.execute(
                query,
                parameters,
            ).fetchall()

        return [
            self._row_to_request(row)
            for row in rows
        ]

    # ========================================================
    # Claim a recovery request
    # ========================================================

    def claim_recovery(
        self,
        recovery_id: str,
    ) -> RecoveryRequest:

        now = utc_now()

        expiration = now + timedelta(
            seconds=self.claim_timeout_seconds
        )

        claim_token = secrets.token_urlsafe(32)

        with self.registry.connection() as connection:

            connection.execute(
                "BEGIN IMMEDIATE"
            )

            cursor = connection.execute(
                """
                UPDATE table_recoveries

                SET
                    status = ?,
                    attempt_count = attempt_count + 1,
                    claim_token = ?,
                    claim_expires_at = ?,
                    updated_at = ?

                WHERE recovery_id = ?

                AND status IN (?, ?)

                AND attempt_count < max_attempts

                AND image_path IS NOT NULL

                AND image_hash IS NOT NULL

                AND EXISTS (
                    SELECT 1
                    FROM documents AS d

                    WHERE d.document_id =
                        table_recoveries.document_id

                    AND d.content_hash =
                        table_recoveries.content_hash
                )
                """,
                (
                    RecoveryStatus.IN_PROGRESS.value,
                    claim_token,
                    expiration.isoformat(),
                    now.isoformat(),
                    recovery_id,
                    RecoveryStatus.IMAGE_READY.value,
                    RecoveryStatus.RETRY_PENDING.value,
                ),
            )

            if cursor.rowcount != 1:

                raise TableRecoveryError(
                    "Recovery request is not claimable"
                )

            row = connection.execute(
                """
                SELECT *
                FROM table_recoveries
                WHERE recovery_id = ?
                """,
                (recovery_id,),
            ).fetchone()

        return self._row_to_request(row)

    # ========================================================
    # Validate ownership of active recovery
    # ========================================================

    @staticmethod
    def _validate_claim(
        request: RecoveryRequest,
        claim_token: str,
    ) -> None:

        if (
            request.status
            != RecoveryStatus.IN_PROGRESS
        ):

            raise TableRecoveryError(
                "Recovery request is not in progress"
            )

        if not request.claim_token:

            raise TableRecoveryError(
                "Recovery request has no active claim"
            )

        if not secrets.compare_digest(
            request.claim_token,
            claim_token,
        ):

            raise TableRecoveryError(
                "Invalid recovery claim token"
            )

        if (
            request.claim_expires_at is None
            or request.claim_expires_at <= utc_now()
        ):

            raise TableRecoveryError(
                "Recovery claim has expired"
            )

    # ========================================================
    # Recovery statistics
    # ========================================================

    def get_statistics(
        self,
        document_id: str | None = None,
    ) -> dict:

        query = """
            SELECT
                status,
                COUNT(*) AS count
            FROM table_recoveries
        """

        parameters = []

        if document_id is not None:

            query += """
                WHERE document_id = ?
            """

            parameters.append(
                document_id
            )

        query += """
            GROUP BY status
        """

        with self.registry.connection() as connection:

            rows = connection.execute(
                query,
                parameters,
            ).fetchall()

        counts = {
            status.value: 0
            for status in RecoveryStatus
        }

        for row in rows:

            counts[row["status"]] = (
                row["count"]
            )

        return {
            "document_id": document_id,
            "total_recoveries": sum(
                counts.values()
            ),
            "by_status": counts,
            "outstanding": (
                counts["pending"]
                + counts["image_ready"]
                + counts["in_progress"]
                + counts["validating"]
                + counts["retry_pending"]
            ),
            "completed": (
                counts["recovered"]
                + counts["quarantined"]
            ),
        }

    
    # ========================================================
    # Resolve OpenClaw sandbox workspace dynamically
    # ========================================================

    def _resolve_sandbox_workspace(self) -> Path:

        openclaw_command = shutil.which("openclaw")

        if openclaw_command is None:

            fallback = (
                Path.home()
                / ".npm-global"
                / "bin"
                / "openclaw"
            )

            if not fallback.is_file():
                raise TableRecoveryError(
                    "OpenClaw CLI is unavailable"
                )

            openclaw_command = str(fallback)

        try:

            result = subprocess.run(
                [
                    openclaw_command,
                    "sandbox",
                    "explain",
                    "--agent",
                    "main",
                    "--json",
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )

            configuration = json.loads(
                result.stdout
            )

        except (
            subprocess.SubprocessError,
            OSError,
            json.JSONDecodeError,
        ) as error:

            raise TableRecoveryError(
                f"Unable to resolve OpenClaw sandbox: {error}"
            ) from error

        if configuration.get("agentId") != "main":

            raise TableRecoveryError(
                "Unexpected OpenClaw agent"
            )

        sandbox = configuration.get(
            "sandbox",
            {},
        )

        if (
            sandbox.get("backend") != "docker"
            or sandbox.get("mode") != "all"
            or sandbox.get("scope") != "agent"
            or sandbox.get("workspaceAccess") != "ro"
            or sandbox.get("sessionIsSandboxed") is not True
        ):

            raise TableRecoveryError(
                "Unexpected OpenClaw sandbox configuration"
            )

        if (
            configuration
            .get("elevated", {})
            .get("enabled") is not False
        ):

            raise TableRecoveryError(
                "Elevated permissions must remain disabled"
            )

        workspace_value = sandbox.get(
            "effectiveHostWorkspaceRoot"
        )

        if not workspace_value:

            raise TableRecoveryError(
                "OpenClaw did not provide a workspace root"
            )

        workspace = Path(
            workspace_value
        ).expanduser().resolve()

        authorized_root = (
            Path.home()
            / ".openclaw"
            / "sandboxes"
        ).resolve()

        if (
            workspace == authorized_root
            or not workspace.is_relative_to(
                authorized_root
            )
        ):

            raise TableRecoveryError(
                "Workspace escapes authorized sandbox root"
            )

        if not workspace.is_dir():

            raise TableRecoveryError(
                "Sandbox workspace does not exist"
            )

        workspace_mount = None
        agent_mount = None

        for mount in sandbox.get(
            "workspaceMounts",
            [],
        ):

            if mount.get("containerRoot") == "/workspace":

                workspace_mount = mount

            elif mount.get("containerRoot") == "/agent":

                agent_mount = mount

        if workspace_mount is None:

            raise TableRecoveryError(
                "Sandbox workspace mount is missing"
            )

        if workspace_mount.get("writable") is not False:

            raise TableRecoveryError(
                "Sandbox workspace must be read-only"
            )

        mounted_workspace = Path(
            workspace_mount["hostRoot"]
        ).resolve()

        if mounted_workspace != workspace:

            raise TableRecoveryError(
                "Sandbox workspace mount mismatch"
            )

        expected_agent_root = (
            PROJECT_ROOT / "openclaw"
        ).resolve()

        if (
            agent_mount is None
            or agent_mount.get("writable") is not False
            or Path(
                agent_mount["hostRoot"]
            ).resolve() != expected_agent_root
        ):

            raise TableRecoveryError(
                "Sandbox does not belong to GraphClaw"
            )

        return workspace

    # ========================================================
    # Load current document revision and target table
    # ========================================================

    def _load_recovery_context(
        self,
        request: RecoveryRequest,
    ) -> tuple[ParsedDocument, ParsedTable]:

        document = self.registry.get_document(
            request.document_id
        )

        if document is None:

            raise TableRecoveryError(
                "Recovery document is not registered"
            )

        if (
            document.content_hash
            != request.content_hash
        ):

            raise TableRecoveryError(
                "Recovery belongs to an outdated revision"
            )

        parsed = self.storage.load(
            document
        )

        matching_tables = [
            table
            for table in parsed.tables
            if table.table_id == request.table_id
        ]

        if len(matching_tables) != 1:

            raise TableRecoveryError(
                "Recovery table is missing or ambiguous"
            )

        table = matching_tables[0]

        return parsed, table

    # ========================================================
    # Calculate image integrity hash
    # ========================================================

    @staticmethod
    def _hash_image(path: Path) -> str:

        digest = hashlib.sha256()

        with path.open("rb") as file:

            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):

                digest.update(chunk)

        return digest.hexdigest()

    # ========================================================
    # Verify recovery image
    # ========================================================

    def _verify_image_integrity(
        self,
        path: Path,
        expected_hash: str,
    ) -> None:

        if not path.is_file():

            raise TableRecoveryError(
                "Recovery image does not exist"
            )

        if path.suffix.lower() != ".png":

            raise TableRecoveryError(
                "Recovery image must be PNG"
            )

        file_size = path.stat().st_size

        if not 8 <= file_size <= 20 * 1024 * 1024:

            raise TableRecoveryError(
                "Recovery image size is invalid"
            )

        with path.open("rb") as file:

            signature = file.read(8)

        if signature != b"\x89PNG\r\n\x1a\n":

            raise TableRecoveryError(
                "Invalid PNG file signature"
            )

        actual_hash = self._hash_image(
            path
        )

        if actual_hash != expected_hash:

            raise TableRecoveryError(
                "Recovery image integrity check failed"
            )

    # ========================================================
    # Resolve permanent rendered image
    # ========================================================

    def _resolve_recovery_image(
        self,
        request: RecoveryRequest,
        parsed: ParsedDocument,
        table: ParsedTable,
    ) -> tuple[Path, str]:

        if request.page_number is None:

            raise TableRecoveryError(
                "Recovery request has no PDF page number"
            )

        document_directory = (
            self.storage.get_document_directory(
                parsed.document
            )
        )

        image_directory = (
            document_directory / "recovery_images"
        ).resolve()

        if not image_directory.is_relative_to(
            document_directory
        ):

            raise TableRecoveryError(
                "Recovery image directory escapes document root"
            )

        # Render only the requested defective table,
        # rather than every unresolved table again.

        render_document = parsed.model_copy(
            deep=True
        )

        render_document.tables = [
            table.model_copy(deep=True)
        ]

        render_document.refresh_statistics()

        rendering_result = (
            self.renderer.render_recovery_pages(
                render_document
            )
        )

        matching_images = [
            image
            for image in rendering_result.images
            if (
                image.page_number == request.page_number
                and image.document_id == request.document_id
                and image.content_hash == request.content_hash
                and request.table_id in image.table_ids
            )
        ]

        if len(matching_images) != 1:

            raise TableRecoveryError(
                "Unable to render recovery page: "
                + str(rendering_result.errors)
            )

        image = matching_images[0]

        image_path = Path(
            image.image_path
        )

        if not image_path.is_absolute():

            image_path = (
                PROJECT_ROOT / image_path
            )

        image_path = image_path.resolve()

        if not image_path.is_relative_to(
            image_directory
        ):

            raise TableRecoveryError(
                "Rendered image escapes authorized directory"
            )

        self._verify_image_integrity(
            image_path,
            image.image_hash,
        )

        return image_path, image.image_hash

    # ========================================================
    # Resolve temporary staging directory
    # ========================================================

    def _get_staging_directory(
        self,
        workspace: Path,
    ) -> Path:

        directory = (
            workspace
            / "recovery_images"
            / "graphclaw"
        )

        if not directory.resolve().is_relative_to(
            workspace
        ):

            raise TableRecoveryError(
                "Staging directory escapes sandbox"
            )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        return directory.resolve()

    # ========================================================
    # Stage recovery image inside OpenClaw workspace
    # ========================================================

    def _stage_image(
        self,
        recovery_id: str,
        source_path: Path,
        image_hash: str,
    ) -> str:

        if (
            len(recovery_id) != 64
            or any(
                character not in "0123456789abcdef"
                for character in recovery_id
            )
        ):

            raise TableRecoveryError(
                "Invalid recovery identifier"
            )

        self._verify_image_integrity(
            source_path,
            image_hash,
        )

        workspace = (
            self._resolve_sandbox_workspace()
        )

        staging_directory = (
            self._get_staging_directory(
                workspace
            )
        )

        filename = f"{recovery_id}.png"

        destination = (
            staging_directory / filename
        )

        if not destination.resolve().is_relative_to(
            staging_directory
        ):

            raise TableRecoveryError(
                "Staged image escapes authorized directory"
            )

        temporary_path = None

        try:

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=staging_directory,
                prefix=".recovery-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                with source_path.open("rb") as source:

                    shutil.copyfileobj(
                        source,
                        temporary_file,
                    )

                temporary_file.flush()

                os.fsync(
                    temporary_file.fileno()
                )

            self._verify_staged_bytes(
                temporary_path,
                image_hash,
            )

            os.chmod(
                temporary_path,
                0o644,
            )

            os.replace(
                temporary_path,
                destination,
            )

            self._verify_image_integrity(
                destination,
                image_hash,
            )

        finally:

            if temporary_path is not None:

                temporary_path.unlink(
                    missing_ok=True
                )

        return (
            "/workspace/recovery_images/"
            f"graphclaw/{filename}"
        )

    # ========================================================
    # Verify temporary copied bytes
    # ========================================================

    def _verify_staged_bytes(
        self,
        path: Path,
        expected_hash: str,
    ) -> None:

        if self._hash_image(path) != expected_hash:

            raise TableRecoveryError(
                "Staged image does not match source image"
            )

    # ========================================================
    # Prepare image for recovery
    # ========================================================

    def prepare_image(
        self,
        recovery_id: str,
    ) -> dict:

        request = self.get_recovery(
            recovery_id
        )

        allowed_statuses = {
            RecoveryStatus.PENDING,
            RecoveryStatus.IMAGE_READY,
            RecoveryStatus.RETRY_PENDING,
        }

        if request.status not in allowed_statuses:

            raise TableRecoveryError(
                "Recovery request cannot prepare an image "
                f"while in status {request.status.value}"
            )

        if request.attempt_count >= request.max_attempts:

            raise TableRecoveryError(
                "Maximum recovery attempts exhausted"
            )

        parsed, table = (
            self._load_recovery_context(
                request
            )
        )

        if (
            table.quality.status
            != TableQualityStatus.RECOVERY_REQUIRED
        ):

            raise TableRecoveryError(
                "Table no longer requires recovery"
            )

        source_path, image_hash = (
            self._resolve_recovery_image(
                request,
                parsed,
                table,
            )
        )

        # Serialize the staging and state transition
        # against other recovery claims.

        with self.registry.connection() as connection:

            connection.execute(
                "BEGIN IMMEDIATE"
            )

            row = connection.execute(
                """
                SELECT r.*
                FROM table_recoveries AS r

                JOIN documents AS d
                    ON d.document_id = r.document_id
                    AND d.content_hash = r.content_hash

                WHERE r.recovery_id = ?
                """,
                (recovery_id,),
            ).fetchone()

            if row is None:

                raise TableRecoveryError(
                    "Recovery request is no longer current"
                )

            current = self._row_to_request(row)

            if (
                current.status not in allowed_statuses
                or current.attempt_count >= current.max_attempts
            ):

                raise TableRecoveryError(
                    "Recovery state changed during rendering"
                )

            sandbox_image_path = self._stage_image(
                recovery_id,
                source_path,
                image_hash,
            )

            connection.execute(
                """
                UPDATE table_recoveries

                SET
                    status = ?,
                    image_path = ?,
                    image_hash = ?,
                    updated_at = ?

                WHERE recovery_id = ?
                """,
                (
                    RecoveryStatus.IMAGE_READY.value,
                    sandbox_image_path,
                    image_hash,
                    utc_now().isoformat(),
                    recovery_id,
                ),
            )

        return {
            "recovery_id": recovery_id,
            "document_id": request.document_id,
            "content_hash": request.content_hash,
            "document_title": parsed.document.title,
            "table_id": request.table_id,
            "table_title": table.title,
            "table_caption": table.caption,
            "table_identifier": table.table_identifier,
            "page_number": request.page_number,
            "image_path": sandbox_image_path,
            "image_hash": image_hash,
            "original_row_count": table.row_count,
            "original_column_count": table.column_count,
            "quality_issues": [
                issue.model_dump(mode="json")
                for issue in table.quality.issues
            ],
            "table_provenance": [
                reference.model_dump(mode="json")
                for reference in table.provenance
            ],
            "status": RecoveryStatus.IMAGE_READY.value,
        }

    # ========================================================
    # Remove temporary staged recovery image
    # ========================================================

    def cleanup_staged_image(
        self,
        recovery_id: str,
    ) -> bool:

        request = self.get_recovery(
            recovery_id
        )

        if request.status not in {
            RecoveryStatus.RECOVERED,
            RecoveryStatus.QUARANTINED,
        }:

            raise TableRecoveryError(
                "Cannot remove image for active recovery"
            )

        workspace = (
            self._resolve_sandbox_workspace()
        )

        staging_directory = (
            self._get_staging_directory(
                workspace
            )
        )

        destination = (
            staging_directory
            / f"{request.recovery_id}.png"
        )

        if not destination.resolve().is_relative_to(
            staging_directory
        ):

            raise TableRecoveryError(
                "Cleanup path escapes staging directory"
            )

        if not destination.exists():

            return False

        destination.unlink()

        return True


    # ========================================================
    # Load current recovery within a database transaction
    # ========================================================

    def _get_current_recovery(
        self,
        connection: sqlite3.Connection,
        recovery_id: str,
    ) -> RecoveryRequest:

        row = connection.execute(
            """
            SELECT r.*
            FROM table_recoveries AS r

            JOIN documents AS d
                ON d.document_id = r.document_id
                AND d.content_hash = r.content_hash

            WHERE r.recovery_id = ?
            """,
            (recovery_id,),
        ).fetchone()

        if row is None:
            raise TableRecoveryError(
                "Recovery request is missing or outdated"
            )

        return self._row_to_request(row)

    # ========================================================
    # Build reconstructed table
    # ========================================================

    def _build_recovered_table(
        self,
        original: ParsedTable,
        submission: RecoverySubmission,
    ) -> ParsedTable:

        if (
            submission.row_count
            * submission.column_count
            > 50000
        ):
            raise TableRecoveryError(
                "Recovered table exceeds grid size limit"
            )

        cells = []

        for submitted_cell in submission.cells:

            cell = TableCell(
                row_index=submitted_cell.row_index,
                column_index=submitted_cell.column_index,
                raw_text=submitted_cell.raw_text,
                row_span=submitted_cell.row_span,
                column_span=submitted_cell.column_span,
                is_column_header=(
                    submitted_cell.is_column_header
                ),
                is_row_header=(
                    submitted_cell.is_row_header
                ),
                shading=CellShading(
                    submitted_cell.shading
                ),
                uncertain=submitted_cell.uncertain,
                provenance=[
                    reference.model_copy(deep=True)
                    for reference in original.provenance
                ],
            )

            cells.append(cell)

        return ParsedTable(
            table_id=original.table_id,
            title=submission.title or original.title,
            caption=submission.caption or original.caption,
            table_identifier=original.table_identifier,
            sequence_index=original.sequence_index,
            row_count=submission.row_count,
            column_count=submission.column_count,
            cells=cells,
            footnotes=submission.footnotes,
            section_path=original.section_path,
            provenance=original.provenance,
            extraction_method=(
                ExtractionMethod.OPENCLAW_VISION
            ),
            quality=TableQualityAssessment(
                status=TableQualityStatus.UNVALIDATED
            ),
            image_path=original.image_path,
        )

    # ========================================================
    # Replace one table without changing other content
    # ========================================================

    def _replace_table(
        self,
        parsed: ParsedDocument,
        replacement: ParsedTable,
    ) -> ParsedDocument:

        updated = parsed.model_copy(deep=True)

        matching_indexes = [
            index
            for index, table in enumerate(updated.tables)
            if table.table_id == replacement.table_id
        ]

        if len(matching_indexes) != 1:
            raise TableRecoveryError(
                "Replacement table is missing or ambiguous"
            )

        updated.tables[matching_indexes[0]] = replacement

        updated = ParsedDocument.model_validate(
            updated.model_dump(mode="python")
        )

        updated.refresh_statistics()

        return updated

    # ========================================================
    # Update persistent recovery state
    # ========================================================

    def _update_recovery_state(
        self,
        connection: sqlite3.Connection,
        request: RecoveryRequest,
        status: RecoveryStatus,
        error_message: str | None = None,
        result: dict | None = None,
    ) -> None:

        now = utc_now().isoformat()

        completed = status in {
            RecoveryStatus.RECOVERED,
            RecoveryStatus.QUARANTINED,
        }

        connection.execute(
            """
            UPDATE table_recoveries

            SET
                status = ?,
                claim_token = NULL,
                claim_expires_at = NULL,
                last_error = ?,
                result_json = ?,
                updated_at = ?,
                completed_at = ?

            WHERE recovery_id = ?
            """,
            (
                status.value,
                error_message,
                (
                    json.dumps(result, ensure_ascii=False)
                    if result is not None
                    else None
                ),
                now,
                now if completed else None,
                request.recovery_id,
            ),
        )

    # ========================================================
    # Quarantine unrecoverable table
    # ========================================================

    def _quarantine_table(
        self,
        parsed: ParsedDocument,
        table: ParsedTable,
        reason: str,
    ) -> ParsedDocument:

        quarantined = table.model_copy(deep=True)

        quarantined.quality = TableQualityAssessment(
            status=TableQualityStatus.QUARANTINED,
            issues=[
                *table.quality.issues,
                TableQualityIssue(
                    code="RECOVERY_EXHAUSTED",
                    message=reason[:4000],
                    requires_recovery=False,
                ),
            ],
            validated_at=utc_now(),
        )

        return self._replace_table(
            parsed,
            quarantined,
        )

    # ========================================================
    # Handle unsuccessful recovery attempt
    # ========================================================

    def _record_failed_attempt(
        self,
        connection: sqlite3.Connection,
        request: RecoveryRequest,
        parsed: ParsedDocument,
        original: ParsedTable,
        reason: str,
        terminal: bool = False,
    ) -> dict:

        reason = reason[:4000]

        attempts_remaining = max(
            0,
            request.max_attempts - request.attempt_count,
        )

        if attempts_remaining > 0 and not terminal:

            status = RecoveryStatus.RETRY_PENDING

        else:

            updated = self._quarantine_table(
                parsed,
                original,
                reason,
            )

            self.storage.save(updated)

            status = RecoveryStatus.QUARANTINED

        result = {
            "recovery_id": request.recovery_id,
            "document_id": request.document_id,
            "table_id": request.table_id,
            "status": status.value,
            "attempt_count": request.attempt_count,
            "attempts_remaining": (
                attempts_remaining
                if status == RecoveryStatus.RETRY_PENDING
                else 0
            ),
            "error": reason,
        }

        self._update_recovery_state(
            connection,
            request,
            status,
            error_message=reason,
            result=result,
        )

        return result

    # ========================================================
    # Best-effort cleanup after completed recovery
    # ========================================================

    def _cleanup_completed_recovery(
        self,
        result: dict,
    ) -> dict:

        if result.get("status") not in {
            RecoveryStatus.RECOVERED.value,
            RecoveryStatus.QUARANTINED.value,
        }:
            return result

        try:
            result["staged_image_removed"] = (
                self.cleanup_staged_image(
                    result["recovery_id"]
                )
            )

        except Exception:
            # Cleanup failure must not invalidate a
            # successfully committed recovery.
            result["cleanup_warning"] = (
                "Temporary image cleanup failed"
            )

        return result

    # ========================================================
    # Submit reconstructed table
    # ========================================================

    def submit_recovery(
        self,
        submission: RecoverySubmission,
    ) -> dict:

        submission = RecoverySubmission.model_validate(
            submission
        )

        with self.registry.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            request = self._get_current_recovery(
                connection,
                submission.recovery_id,
            )

            self._validate_claim(
                request,
                submission.claim_token,
            )

            parsed, original = (
                self._load_recovery_context(request)
            )

            if (
                original.quality.status
                != TableQualityStatus.RECOVERY_REQUIRED
            ):
                raise TableRecoveryError(
                    "Table no longer requires recovery"
                )

            try:

                reconstructed = (
                    self._build_recovered_table(
                        original,
                        submission,
                    )
                )

                assessment = self.validator.validate_table(
                    reconstructed,
                    parsed.document.document_format,
                )

                reconstructed.quality = assessment

            except (ValueError, TableRecoveryError) as error:

                result = self._record_failed_attempt(
                    connection,
                    request,
                    parsed,
                    original,
                    f"Invalid reconstruction: {error}",
                )

            else:

                if (
                    assessment.status
                    != TableQualityStatus.RECOVERED
                ):

                    issues = [
                        f"{issue.code}: {issue.message}"
                        for issue in assessment.issues
                    ]

                    reason = (
                        "; ".join(issues)
                        or "Reconstructed table failed validation"
                    )

                    result = self._record_failed_attempt(
                        connection,
                        request,
                        parsed,
                        original,
                        reason,
                        terminal=True,
                    )

                else:

                    updated = self._replace_table(
                        parsed,
                        reconstructed,
                    )

                    updated.warnings.extend(
                        [
                            (
                                f"Vision recovery "
                                f"{request.table_id}: "
                                f"{warning[:1000]}"
                            )
                            for warning in submission.warnings
                        ]
                    )

                    self.storage.save(updated)

                    result = {
                        "recovery_id": request.recovery_id,
                        "document_id": request.document_id,
                        "content_hash": request.content_hash,
                        "table_id": request.table_id,
                        "page_number": request.page_number,
                        "status": (
                            RecoveryStatus.RECOVERED.value
                        ),
                        "row_count": reconstructed.row_count,
                        "column_count": (
                            reconstructed.column_count
                        ),
                        "cell_count": len(reconstructed.cells),
                        "attempt_count": request.attempt_count,
                        "validation_issues": [
                            issue.model_dump(mode="json")
                            for issue in assessment.issues
                        ],
                    }

                    self._update_recovery_state(
                        connection,
                        request,
                        RecoveryStatus.RECOVERED,
                        result=result,
                    )

        return self._cleanup_completed_recovery(result)

    # ========================================================
    # Explicitly report a failed vision attempt
    # ========================================================

    def fail_recovery(
        self,
        recovery_id: str,
        claim_token: str,
        reason: str,
    ) -> dict:

        if not reason.strip():
            raise ValueError(
                "Failure reason is required"
            )

        with self.registry.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            request = self._get_current_recovery(
                connection,
                recovery_id,
            )

            self._validate_claim(
                request,
                claim_token,
            )

            parsed, original = (
                self._load_recovery_context(request)
            )

            if (
                original.quality.status
                != TableQualityStatus.RECOVERY_REQUIRED
            ):
                raise TableRecoveryError(
                    "Table no longer requires recovery"
                )

            result = self._record_failed_attempt(
                connection,
                request,
                parsed,
                original,
                reason,
            )

        return self._cleanup_completed_recovery(result)

    # ========================================================
    # Reconcile interrupted recovery transactions
    # ========================================================

    def reconcile_recoveries(
        self,
        limit: int = 100,
    ) -> dict:

        if not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000"
            )

        reconciled = []
        errors = []

        with self.registry.connection() as connection:

            rows = connection.execute(
                """
                SELECT r.recovery_id
                FROM table_recoveries AS r

                JOIN documents AS d
                    ON d.document_id = r.document_id
                    AND d.content_hash = r.content_hash

                WHERE r.status IN (?, ?, ?)

                ORDER BY r.updated_at ASC
                LIMIT ?
                """,
                (
                    RecoveryStatus.IN_PROGRESS.value,
                    RecoveryStatus.VALIDATING.value,
                    RecoveryStatus.RETRY_PENDING.value,
                    limit,
                ),
            ).fetchall()

        for row in rows:

            recovery_id = row["recovery_id"]

            try:

                with self.registry.connection() as connection:

                    connection.execute("BEGIN IMMEDIATE")

                    request = self._get_current_recovery(
                        connection,
                        recovery_id,
                    )

                    if request.status not in {
                        RecoveryStatus.IN_PROGRESS,
                        RecoveryStatus.VALIDATING,
                        RecoveryStatus.RETRY_PENDING,
                    }:
                        continue

                    parsed, table = (
                        self._load_recovery_context(request)
                    )

                    if (
                        table.quality.status
                        == TableQualityStatus.RECOVERED
                        and table.extraction_method
                        == ExtractionMethod.OPENCLAW_VISION
                    ):

                        status = RecoveryStatus.RECOVERED

                    elif (
                        table.quality.status
                        == TableQualityStatus.QUARANTINED
                    ):

                        status = RecoveryStatus.QUARANTINED

                    else:
                        continue

                    result = {
                        "recovery_id": recovery_id,
                        "document_id": request.document_id,
                        "table_id": request.table_id,
                        "status": status.value,
                        "reconciled": True,
                    }

                    self._update_recovery_state(
                        connection,
                        request,
                        status,
                        result=result,
                    )

                reconciled.append(
                    self._cleanup_completed_recovery(result)
                )

            except Exception as error:

                errors.append({
                    "recovery_id": recovery_id,
                    "error": str(error)[:1000],
                })

        return {
            "reconciled_count": len(reconciled),
            "reconciled": reconciled,
            "errors": errors,
        }

    # ========================================================
    # Expire abandoned claims
    # ========================================================

    def expire_claims(
        self,
        limit: int = 100,
    ) -> dict:

        if not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000"
            )

        reconciliation = self.reconcile_recoveries(
            limit=limit
        )

        expired = []
        errors = []

        with self.registry.connection() as connection:

            rows = connection.execute(
                """
                SELECT r.recovery_id
                FROM table_recoveries AS r

                JOIN documents AS d
                    ON d.document_id = r.document_id
                    AND d.content_hash = r.content_hash

                WHERE r.status = ?
                AND r.claim_expires_at IS NOT NULL
                AND r.claim_expires_at <= ?

                ORDER BY r.claim_expires_at ASC
                LIMIT ?
                """,
                (
                    RecoveryStatus.IN_PROGRESS.value,
                    utc_now().isoformat(),
                    limit,
                ),
            ).fetchall()

        for row in rows:

            recovery_id = row["recovery_id"]

            try:

                with self.registry.connection() as connection:

                    connection.execute("BEGIN IMMEDIATE")

                    request = self._get_current_recovery(
                        connection,
                        recovery_id,
                    )

                    if (
                        request.status
                        != RecoveryStatus.IN_PROGRESS
                        or request.claim_expires_at is None
                        or request.claim_expires_at > utc_now()
                    ):
                        continue

                    parsed, original = (
                        self._load_recovery_context(request)
                    )

                    if (
                        original.quality.status
                        != TableQualityStatus.RECOVERY_REQUIRED
                    ):
                        raise TableRecoveryError(
                            "Recovery requires reconciliation"
                        )

                    result = self._record_failed_attempt(
                        connection,
                        request,
                        parsed,
                        original,
                        "Recovery claim expired",
                    )

                expired.append(
                    self._cleanup_completed_recovery(result)
                )

            except Exception as error:

                errors.append({
                    "recovery_id": recovery_id,
                    "error": str(error)[:1000],
                })

        return {
            "expired_count": len(expired),
            "expired": expired,
            "reconciliation": reconciliation,
            "errors": errors,
        }
