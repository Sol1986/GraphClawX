
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.acquisition.models import (
    DocumentSource,
    DocumentStatus,
    FinancialDocument,
    utc_now,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "registry.db"


class DocumentRegistry:
    """Persistent registry for financial document processing."""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_DB_PATH,
    ) -> None:

        self.db_path = Path(db_path)

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.initialize()

    @contextmanager
    def connection(
        self,
    ) -> Iterator[sqlite3.Connection]:
        """Create a managed SQLite connection."""

        conn = sqlite3.connect(
            self.db_path,
            timeout=30,
        )

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")

        try:
            yield conn
            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    def initialize(self) -> None:
        """Create registry tables and indexes."""

        with self.connection() as conn:

            conn.execute("PRAGMA journal_mode = WAL")

            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    source_identifier TEXT NOT NULL,
                    status TEXT NOT NULL,
                    content_hash TEXT,
                    publication_date TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,

                    UNIQUE(source, source_identifier)
                );

                CREATE TABLE IF NOT EXISTS document_revisions (
                    revision_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    local_path TEXT NOT NULL,
                    file_size_bytes INTEGER,
                    downloaded_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,

                    FOREIGN KEY(document_id)
                        REFERENCES documents(document_id),

                    UNIQUE(document_id, content_hash)
                );

                CREATE INDEX IF NOT EXISTS idx_documents_status
                    ON documents(status);

                CREATE INDEX IF NOT EXISTS idx_documents_source
                    ON documents(source);

                CREATE INDEX IF NOT EXISTS idx_documents_date
                    ON documents(publication_date);

                CREATE INDEX IF NOT EXISTS idx_revisions_hash
                    ON document_revisions(content_hash);
                """
            )

    def register_document(
        self,
        document: FinancialDocument,
    ) -> bool:
        """
        Register a newly discovered document.

        Returns True when a new document is registered.
        Returns False when the document already exists.
        """

        with self.connection() as conn:

            cursor = conn.execute(
                """
                INSERT INTO documents (
                    document_id,
                    source,
                    source_identifier,
                    status,
                    content_hash,
                    publication_date,
                    updated_at,
                    metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO NOTHING
                """,
                (
                    document.document_id,
                    document.source.value,
                    document.source_identifier,
                    document.status.value,
                    document.content_hash,
                    document.publication_date.isoformat(),
                    document.updated_at.isoformat(),
                    document.model_dump_json(),
                ),
            )

            return cursor.rowcount == 1

    def get_document(
        self,
        document_id: str,
    ) -> FinancialDocument | None:
        """Retrieve a document by its stable identifier."""

        with self.connection() as conn:

            row = conn.execute(
                """
                SELECT metadata_json
                FROM documents
                WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()

        if row is None:
            return None

        return FinancialDocument.model_validate_json(
            row["metadata_json"]
        )

    def document_exists(
        self,
        document_id: str,
    ) -> bool:
        """Check whether a document is registered."""

        return self.get_document(document_id) is not None

    def _update_document(
        self,
        conn: sqlite3.Connection,
        document: FinancialDocument,
    ) -> None:
        """Persist document metadata using an existing connection."""

        document.updated_at = utc_now()

        cursor = conn.execute(
            """
            UPDATE documents
            SET
                status = ?,
                content_hash = ?,
                publication_date = ?,
                updated_at = ?,
                metadata_json = ?
            WHERE document_id = ?
            """,
            (
                document.status.value,
                document.content_hash,
                document.publication_date.isoformat(),
                document.updated_at.isoformat(),
                document.model_dump_json(),
                document.document_id,
            ),
        )

        if cursor.rowcount != 1:
            raise KeyError(
                f"Document not registered: {document.document_id}"
            )

    def update_document(
        self,
        document: FinancialDocument,
    ) -> None:
        """Update an existing document's processing state."""

        with self.connection() as conn:
            self._update_document(conn, document)

    def record_download(
        self,
        document_id: str,
        local_path: str,
        content_hash: str,
        file_size_bytes: int,
    ) -> FinancialDocument:
        """Record a successful download and preserve its revision."""

        if file_size_bytes < 0:
            raise ValueError("File size cannot be negative.")

        with self.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                """
                SELECT metadata_json
                FROM documents
                WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()

            if row is None:
                raise KeyError(
                    f"Document not registered: {document_id}"
                )

            document = FinancialDocument.model_validate_json(
                row["metadata_json"]
            )

            # Identical content does not reset processing status.
            if document.content_hash == content_hash:
                return document

            document.local_path = local_path
            document.content_hash = content_hash
            document.file_size_bytes = file_size_bytes
            document.downloaded_at = utc_now()

            # New content must be processed again.
            document.status = DocumentStatus.DOWNLOADED
            document.ontology_version = None
            document.processed_at = None
            document.retry_count = 0
            document.error_message = None

            conn.execute(
                """
                INSERT INTO document_revisions (
                    document_id,
                    content_hash,
                    local_path,
                    file_size_bytes,
                    downloaded_at,
                    metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id, content_hash)
                    DO NOTHING
                """,
                (
                    document.document_id,
                    content_hash,
                    local_path,
                    file_size_bytes,
                    document.downloaded_at.isoformat(),
                    document.model_dump_json(),
                ),
            )

            self._update_document(conn, document)

        return document

    def get_revisions(
        self,
        document_id: str,
    ) -> list[dict]:
        """Retrieve historical content revisions."""

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM document_revisions
                WHERE document_id = ?
                ORDER BY revision_id
                """,
                (document_id,),
            ).fetchall()

        return [dict(row) for row in rows]

    def list_documents(
        self,
        status: DocumentStatus | None = None,
        source: DocumentSource | None = None,
    ) -> list[FinancialDocument]:
        """Retrieve documents with optional filters."""

        query = "SELECT metadata_json FROM documents"

        conditions = []
        parameters = []

        if status is not None:
            conditions.append("status = ?")
            parameters.append(status.value)

        if source is not None:
            conditions.append("source = ?")
            parameters.append(source.value)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY publication_date DESC"

        with self.connection() as conn:

            rows = conn.execute(
                query,
                parameters,
            ).fetchall()

        return [
            FinancialDocument.model_validate_json(
                row["metadata_json"]
            )
            for row in rows
        ]

    def mark_failed(
        self,
        document_id: str,
        error_message: str,
    ) -> None:
        """Record a processing failure."""

        with self.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                """
                SELECT metadata_json
                FROM documents
                WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()

            if row is None:
                raise KeyError(
                    f"Document not registered: {document_id}"
                )

            document = FinancialDocument.model_validate_json(
                row["metadata_json"]
            )

            document.status = DocumentStatus.FAILED
            document.error_message = error_message
            document.retry_count += 1

            self._update_document(conn, document)

    def get_statistics(self) -> dict:
        """Return current document processing statistics."""

        with self.connection() as conn:

            total = conn.execute(
                "SELECT COUNT(*) FROM documents"
            ).fetchone()[0]

            revisions = conn.execute(
                "SELECT COUNT(*) FROM document_revisions"
            ).fetchone()[0]

            status_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM documents
                GROUP BY status
                """
            ).fetchall()

            source_rows = conn.execute(
                """
                SELECT source, COUNT(*) AS count
                FROM documents
                GROUP BY source
                """
            ).fetchall()

        return {
            "total_documents": total,
            "total_revisions": revisions,
            "by_status": {
                row["status"]: row["count"]
                for row in status_rows
            },
            "by_source": {
                row["source"]: row["count"]
                for row in source_rows
            },
        }


if __name__ == "__main__":

    registry = DocumentRegistry()

    print("GraphClaw document registry initialized.")
    print(f"Database: {registry.db_path}")
    print(registry.get_statistics())
