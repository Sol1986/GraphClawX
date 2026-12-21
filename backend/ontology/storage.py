
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from backend.ontology.models import (
    OntologyDefinition,
    OntologyStatus,
)


# ============================================================
# Configuration
# ============================================================


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_ONTOLOGY_ROOT = (
    PROJECT_ROOT / "data" / "ontology"
)

VERSION_PATTERN = re.compile(
    r"^(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)$"
)


class OntologyStorageError(Exception):
    pass


# ============================================================
# Ontology storage
# ============================================================


class OntologyStorage:

    def __init__(
        self,
        root: Path | str = DEFAULT_ONTOLOGY_ROOT,
    ):

        self.root = Path(root).resolve()

        self.proposed_dir = self.root / "proposed"
        self.approved_dir = self.root / "approved"
        self.rejected_dir = self.root / "rejected"

        self.active_path = self.root / "active.json"

        self.initialize()

    # ========================================================
    # Initialization
    # ========================================================

    def initialize(self) -> None:

        for directory in (
            self.root,
            self.proposed_dir,
            self.approved_dir,
            self.rejected_dir,
        ):

            directory.mkdir(
                parents=True,
                exist_ok=True,
            )

    # ========================================================
    # Path validation
    # ========================================================

    @staticmethod
    def _validate_id(ontology_id: str) -> str:

        try:

            return str(UUID(ontology_id))

        except (ValueError, TypeError, AttributeError) as exc:

            raise OntologyStorageError(
                "Invalid ontology identifier"
            ) from exc

    @staticmethod
    def _validate_version(version: str) -> str:

        if not VERSION_PATTERN.fullmatch(version):

            raise OntologyStorageError(
                f"Invalid ontology version: {version}"
            )

        return version

    def _proposal_path(
        self,
        ontology_id: str,
    ) -> Path:

        ontology_id = self._validate_id(ontology_id)

        return (
            self.proposed_dir
            / f"proposal_{ontology_id}.json"
        )

    def _approved_path(
        self,
        version: str,
    ) -> Path:

        version = self._validate_version(version)

        return (
            self.approved_dir
            / f"ontology_v{version}.json"
        )

    def _rejected_path(
        self,
        ontology_id: str,
    ) -> Path:

        ontology_id = self._validate_id(ontology_id)

        return (
            self.rejected_dir
            / f"proposal_{ontology_id}.json"
        )

    # ========================================================
    # Atomic file operations
    # ========================================================

    @staticmethod
    def _atomic_write(
        destination: Path,
        content: str,
        overwrite: bool = False,
    ) -> None:

        temporary_path = None

        try:

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=destination.parent,
                prefix=".ontology_",
                suffix=".tmp",
                delete=False,
            ) as temporary:

                temporary_path = Path(
                    temporary.name
                )

                temporary.write(content)

                temporary.flush()

                os.fsync(
                    temporary.fileno()
                )

            if overwrite:

                os.replace(
                    temporary_path,
                    destination,
                )

            else:

                # Publish without replacing an existing
                # immutable ontology or proposal.
                os.link(
                    temporary_path,
                    destination,
                )

        except FileExistsError as exc:

            raise OntologyStorageError(
                f"File already exists: {destination.name}"
            ) from exc

        finally:

            if (
                temporary_path is not None
                and temporary_path.exists()
            ):

                temporary_path.unlink()

    @staticmethod
    def _hash_file(path: Path) -> str:

        digest = hashlib.sha256()

        with path.open("rb") as file:

            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):

                digest.update(chunk)

        return digest.hexdigest()

    # ========================================================
    # Serialization
    # ========================================================

    @staticmethod
    def _serialize(
        ontology: OntologyDefinition,
    ) -> str:

        validated = OntologyDefinition.model_validate(
            ontology.model_dump()
        )

        return validated.model_dump_json(
            indent=2
        ) + "\n"

    @staticmethod
    def _load(
        path: Path,
    ) -> OntologyDefinition:

        if not path.is_file():

            raise OntologyStorageError(
                f"Ontology file not found: {path.name}"
            )

        try:

            return OntologyDefinition.model_validate_json(
                path.read_text(
                    encoding="utf-8"
                )
            )

        except (ValueError, OSError) as exc:

            raise OntologyStorageError(
                f"Unable to load ontology: {path.name}"
            ) from exc

    # ========================================================
    # Proposed ontologies
    # ========================================================

    def save_proposal(
        self,
        ontology: OntologyDefinition,
    ) -> Path:

        if ontology.status != OntologyStatus.PROPOSED:

            raise OntologyStorageError(
                "Only proposed ontologies can be "
                "saved as proposals"
            )

        if ontology.approval is not None:

            raise OntologyStorageError(
                "Proposals cannot contain approval metadata"
            )

        path = self._proposal_path(
            ontology.ontology_id
        )

        self._atomic_write(
            destination=path,
            content=self._serialize(ontology),
        )

        return path

    def get_proposal(
        self,
        ontology_id: str,
    ) -> OntologyDefinition:

        path = self._proposal_path(ontology_id)

        ontology = self._load(path)

        if (
            ontology.ontology_id
            != self._validate_id(ontology_id)
        ):

            raise OntologyStorageError(
                "Proposal identifier mismatch"
            )

        if ontology.status != OntologyStatus.PROPOSED:

            raise OntologyStorageError(
                "Invalid proposal status"
            )

        return ontology

    def list_proposals(
        self,
    ) -> list[OntologyDefinition]:

        proposals = []

        for path in sorted(
            self.proposed_dir.glob("proposal_*.json")
        ):

            ontology_id = path.stem.removeprefix(
                "proposal_"
            )

            ontology = self.get_proposal(
                ontology_id
            )

            # A proposal may already have been approved
            # or rejected while its original file remains
            # available for audit purposes.

            approved_path = self._approved_path(
                ontology.version
            )

            if approved_path.exists():

                approved = self.get_approved(
                    ontology.version
                )

                if (
                    approved.ontology_id
                    == ontology.ontology_id
                ):

                    continue

            if self._rejected_path(
                ontology.ontology_id
            ).exists():

                continue

            proposals.append(ontology)

        return sorted(
            proposals,
            key=lambda item: item.created_at,
            reverse=True,
        )

    # ========================================================
    # Approved ontology versions
    # ========================================================

    def save_approved(
        self,
        ontology: OntologyDefinition,
    ) -> Path:

        if ontology.status != OntologyStatus.APPROVED:

            raise OntologyStorageError(
                "Ontology must be approved before "
                "being stored as an approved version"
            )

        if ontology.approval is None:

            raise OntologyStorageError(
                "Human approval metadata is required"
            )

        path = self._approved_path(
            ontology.version
        )

        self._atomic_write(
            destination=path,
            content=self._serialize(ontology),
        )

        return path

    def get_approved(
        self,
        version: str,
    ) -> OntologyDefinition:

        path = self._approved_path(version)

        ontology = self._load(path)

        if ontology.version != version:

            raise OntologyStorageError(
                "Stored ontology version mismatch"
            )

        if ontology.status != OntologyStatus.APPROVED:

            raise OntologyStorageError(
                "Stored ontology is not approved"
            )

        return ontology

    def list_approved(
        self,
    ) -> list[OntologyDefinition]:

        ontologies = []

        for path in sorted(
            self.approved_dir.glob("ontology_v*.json")
        ):

            version = path.stem.removeprefix(
                "ontology_v"
            )

            ontologies.append(
                self.get_approved(version)
            )

        return sorted(
            ontologies,
            key=lambda item: tuple(
                map(int, item.version.split("."))
            ),
            reverse=True,
        )

    # ========================================================
    # Active ontology
    # ========================================================

    def set_active(
        self,
        version: str,
    ) -> dict:

        ontology = self.get_approved(version)

        path = self._approved_path(version)

        pointer = {
            "ontology_id": ontology.ontology_id,
            "version": ontology.version,
            "filename": path.name,
            "content_hash": self._hash_file(path),
            "activated_at": datetime.now(
                timezone.utc
            ).isoformat(),
        }

        self._atomic_write(
            destination=self.active_path,
            content=json.dumps(
                pointer,
                indent=2,
            ) + "\n",
            overwrite=True,
        )

        return pointer

    def get_active_metadata(
        self,
    ) -> dict | None:

        if not self.active_path.exists():

            return None

        try:

            pointer = json.loads(
                self.active_path.read_text(
                    encoding="utf-8"
                )
            )

            if not isinstance(pointer, dict):

                raise ValueError(
                    "Invalid active ontology pointer"
                )

            required_fields = {
                "ontology_id",
                "version",
                "filename",
                "content_hash",
                "activated_at",
            }

            if not required_fields.issubset(pointer):

                raise ValueError(
                    "Incomplete active ontology pointer"
                )

            if not all(
                isinstance(pointer[key], str)
                for key in required_fields
            ):

                raise ValueError(
                    "Invalid active ontology metadata"
                )

            path = self._approved_path(
                pointer["version"]
            )

            if path.name != pointer["filename"]:

                raise ValueError(
                    "Active ontology filename mismatch"
                )

            if not path.is_file():

                raise ValueError(
                    "Active ontology file is missing"
                )

            if (
                self._hash_file(path)
                != pointer["content_hash"]
            ):

                raise ValueError(
                    "Active ontology integrity check failed"
                )

            return pointer

        except (ValueError, OSError) as exc:

            raise OntologyStorageError(
                "Unable to resolve active ontology"
            ) from exc

    def get_active(
        self,
    ) -> OntologyDefinition | None:

        pointer = self.get_active_metadata()

        if pointer is None:

            return None

        ontology = self.get_approved(
            pointer["version"]
        )

        if (
            ontology.ontology_id
            != pointer["ontology_id"]
        ):

            raise OntologyStorageError(
                "Active ontology identifier mismatch"
            )

        return ontology

    # ========================================================
    # Rejected proposals
    # ========================================================

    def archive_rejected(
        self,
        ontology: OntologyDefinition,
        reason: str,
    ) -> Path:

        if ontology.status != OntologyStatus.REJECTED:

            raise OntologyStorageError(
                "Ontology must have rejected status"
            )

        if not reason.strip():

            raise OntologyStorageError(
                "Rejection reason is required"
            )

        path = self._rejected_path(
            ontology.ontology_id
        )

        payload = {
            "ontology": ontology.model_dump(
                mode="json"
            ),
            "rejection_reason": reason,
            "rejected_at": datetime.now(
                timezone.utc
            ).isoformat(),
        }

        self._atomic_write(
            destination=path,
            content=json.dumps(
                payload,
                indent=2,
                ensure_ascii=False,
            ) + "\n",
        )

        return path

    # ========================================================
    # Statistics
    # ========================================================

    def get_statistics(self) -> dict:

        active = self.get_active()

        return {
            "active_version": (
                active.version
                if active is not None
                else None
            ),
            "active_ontology_id": (
                active.ontology_id
                if active is not None
                else None
            ),
            "pending_proposals": len(
                self.list_proposals()
            ),
            "approved_versions": len(
                self.list_approved()
            ),
            "rejected_proposals": len(
                list(
                    self.rejected_dir.glob(
                        "proposal_*.json"
                    )
                )
            ),
            "active_entity_types": (
                len(active.entity_types)
                if active is not None
                else 0
            ),
            "active_relationship_types": (
                len(active.relationship_types)
                if active is not None
                else 0
            ),
        }


# ============================================================
# CLI
# ============================================================


if __name__ == "__main__":

    storage = OntologyStorage()

    print(
        json.dumps(
            storage.get_statistics(),
            indent=2,
        )
    )
