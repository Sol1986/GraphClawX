from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from backend.extraction.service import ExtractionService
from backend.acquisition.registry import DocumentRegistry
from backend.ontology.manager import OntologyManager


class ExtractionProgress:

    STAGES = (
        "entities_completed",
        "relationships_completed",
        "graph_indexed",
    )

    def __init__(self):

        self.path = Path(
            "data/extraction/progress.json"
        )

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.registry = DocumentRegistry()
        self.ontology_manager = OntologyManager()

    @staticmethod
    def _key(
        document_id: str,
        content_hash: str,
        ontology_version: str,
    ) -> str:

        return (
            f"{document_id}:"
            f"{content_hash}:"
            f"{ontology_version}"
        )

    
    def _get_record(
        self,
        document_id: str,
        content_hash: str,
        ontology_version: str,
    ) -> dict:

        records = ExtractionService._load(self.path)

        key = self._key(
            document_id,
            content_hash,
            ontology_version,
        )

        if key in records:
            return records[key]

        compatible_versions = (
            self.ontology_manager
            .get_compatible_versions()
        )

        if ontology_version in compatible_versions:

            for version in compatible_versions:

                if version == ontology_version:
                    continue

                previous_key = self._key(
                    document_id,
                    content_hash,
                    version,
                )

                previous = records.get(previous_key)

                if previous is None:
                    continue

                return {
                    **previous,
                    "ontology_version": ontology_version,
                    "inherited_from_version": version,
                }

        return {
            "document_id": document_id,
            "content_hash": content_hash,
            "ontology_version": ontology_version,
            "entities_completed": False,
            "relationships_completed": False,
            "graph_indexed": False,
            "updated_at": None,
        }


    def get_progress(
        self,
        document_id: str,
    ) -> dict:

        document = self.registry.get_document(
            document_id
        )

        if document is None:
            raise ValueError("Document not found.")

        if not document.content_hash:
            raise ValueError(
                "Document has not been downloaded."
            )

        ontology = self.ontology_manager.get_active()

        if ontology is None:
            raise ValueError(
                "No active ontology."
            )

        record = self._get_record(
            document_id,
            document.content_hash,
            ontology.version,
        )

        return {
            "title": document.title,
            "document_status": document.status.value,
            **record,
        }

    def mark_stage(
        self,
        document_id: str,
        content_hash: str,
        ontology_version: str,
        stage: str,
    ) -> dict:

        if stage not in self.STAGES:
            raise ValueError(
                f"Unknown processing stage: {stage}"
            )

        document = self.registry.get_document(
            document_id
        )

        if document is None:
            raise ValueError("Document not found.")

        if document.content_hash != content_hash:
            raise ValueError(
                "Document revision has changed."
            )

        ontology = self.ontology_manager.get_active()

        if (
            ontology is None
            or ontology.version != ontology_version
        ):
            raise ValueError(
                "Ontology version is not active."
            )

        records = ExtractionService._load(self.path)

        key = self._key(
            document_id,
            content_hash,
            ontology_version,
        )

        record = self._get_record(
            document_id,
            content_hash,
            ontology_version,
        )

        stage_index = self.STAGES.index(stage)

        for previous in self.STAGES[:stage_index]:

            if not record[previous]:
                raise ValueError(
                    f"Complete {previous} first."
                )

        record[stage] = True

        record["updated_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

        records[key] = record

        ExtractionService._save(
            self.path,
            records,
        )

        return {
            "status": "checkpoint_saved",
            "stage": stage,
            **record,
        }

    
    def get_statistics(self) -> dict:

        records = ExtractionService._load(self.path)

        ontology = self.ontology_manager.get_active()

        version = (
            ontology.version
            if ontology
            else None
        )

        compatible_versions = (
            self.ontology_manager
            .get_compatible_versions()
        )

        current = []
        visited = set()

        for record in records.values():

            document_id = record["document_id"]

            if document_id in visited:
                continue

            if (
                record["ontology_version"]
                not in compatible_versions
            ):
                continue

            document = self.registry.get_document(
                document_id
            )

            if document is None:
                continue

            if (
                document.content_hash
                != record["content_hash"]
            ):
                continue

            visited.add(document_id)

            current.append(
                self._get_record(
                    document_id,
                    document.content_hash,
                    version,
                )
            )

        historical = sum(
            1
            for record in records.values()
            if (
                record["ontology_version"] != version
                or self.registry.get_document(
                    record["document_id"]
                ) is None
                or self.registry.get_document(
                    record["document_id"]
                ).content_hash != record["content_hash"]
            )
        )

        return {
            "active_ontology_version": version,
            "compatible_ontology_versions": (
                compatible_versions
            ),
            "tracked_documents": len(current),
            "entities_completed": sum(
                item["entities_completed"]
                for item in current
            ),
            "relationships_completed": sum(
                item["relationships_completed"]
                for item in current
            ),
            "graph_indexed": sum(
                item["graph_indexed"]
                for item in current
            ),
            "historical_checkpoints": historical,
        }

