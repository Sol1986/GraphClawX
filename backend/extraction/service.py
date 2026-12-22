
from __future__ import annotations

import hashlib
import json
import os
import unicodedata

from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.ontology.manager import OntologyManager
from backend.ontology.content_preparation import (
    OntologyContentPreparation,
)
from backend.extraction.models import (
    Evidence,
    EntitySubmission,
    RelationshipSubmission,
)


class ExtractionService:

    def __init__(self):
        self.ontology_manager = OntologyManager()
        self.content = OntologyContentPreparation()

        self.root = Path("data/extraction")
        self.root.mkdir(parents=True, exist_ok=True)

        self.entities_path = self.root / "entities.json"
        self.relationships_path = (
            self.root / "relationships.json"
        )
        self.gaps_path = self.root / "ontology_gaps.json"

    
    def get_ontology_gaps(
        self,
        document_id: str | None = None,
        ontology_version: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> dict:

        records = self._load(
            self.root / "ontology_gaps.json"
        )

        gaps = [
            {
                **record,
                "gap_id": gap_id,
            }
            for gap_id, record in records.items()
        ]

        if document_id:
            gaps = [
                gap for gap in gaps
                if gap.get("document_id") == document_id
            ]

        if ontology_version:
            gaps = [
                gap for gap in gaps
                if gap.get("ontology_version")
                == ontology_version
            ]

        offset = max(0, offset)
        limit = max(1, min(limit, 50))

        selected = gaps[offset:offset + limit]

        next_offset = (
            offset + len(selected)
            if offset + len(selected) < len(gaps)
            else None
        )

        return {
            "total": len(gaps),
            "offset": offset,
            "returned": len(selected),
            "next_offset": next_offset,
            "gaps": selected,
        }


    # --------------------------------------------------------
    # JSON storage
    # --------------------------------------------------------

    @staticmethod
    def _load(path: Path) -> dict:
        if not path.exists():
            return {}

        return json.loads(
            path.read_text(encoding="utf-8")
        )

    @staticmethod
    def _save(path: Path, data: dict):
        temporary_path = None

        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                delete=False,
            ) as file:
                temporary_path = Path(file.name)

                json.dump(
                    data,
                    file,
                    indent=2,
                    ensure_ascii=False,
                    allow_nan=False,
                )

            os.replace(temporary_path, path)

        finally:
            if temporary_path:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _hash(value) -> str:
        serialized = json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(
            unicodedata.normalize("NFKC", value).split()
        )

    # --------------------------------------------------------
    # Active ontology and document revision
    # --------------------------------------------------------

    def _get_ontology(self, version: str):
        ontology = self.ontology_manager.get_active()

        if ontology is None:
            raise ValueError("No active ontology.")

        if ontology.version != version:
            raise ValueError(
                f"Active ontology is {ontology.version}, "
                f"not {version}."
            )

        return ontology

    def _check_document(self, submission):
        self.content._load_document(
            submission.document_id,
            submission.content_hash,
        )

    # --------------------------------------------------------
    # Evidence verification
    # --------------------------------------------------------

    def _verify_evidence(
        self,
        evidence: Evidence,
        document_id: str,
        content_hash: str,
        cache: dict,
    ):
        if evidence.document_id != document_id:
            raise ValueError("Evidence document mismatch.")

        if evidence.content_hash != content_hash:
            raise ValueError("Evidence revision mismatch.")

        key = (
            document_id,
            content_hash,
            evidence.block_id,
            evidence.table_id,
        )

        if key not in cache:
            cache[key] = self.content.get_evidence(
                document_id=document_id,
                content_hash=content_hash,
                block_id=evidence.block_id,
                table_id=evidence.table_id,
            )

        source = cache[key]

        pages = {
            item.get("page_number")
            for item in source.get("provenance", [])
            if item.get("page_number") is not None
        }

        if pages and evidence.page_number not in pages:
            raise ValueError("Evidence page mismatch.")

        if not pages and evidence.page_number is not None:
            raise ValueError("Unsupported page number.")

        excerpt = self._normalize(evidence.excerpt)

        if not excerpt:
            raise ValueError("Empty evidence excerpt.")

        if evidence.block_id:
            texts = [source["text"]]

        elif evidence.row_index is not None:
            texts = [
                cell.get("raw_text")
                for cell in source.get("cells", [])
                if cell.get("row_index") == evidence.row_index
                and cell.get("column_index")
                == evidence.column_index
                and cell.get("usable") is True
            ]

        else:
            texts = [
                source.get("title"),
                source.get("caption"),
                *source.get("footnotes", []),
            ]

        if not any(
            excerpt in self._normalize(text)
            for text in texts
            if isinstance(text, str)
        ):
            raise ValueError(
                "Evidence excerpt not found in usable "
                "source content."
            )

    # --------------------------------------------------------
    # Basic ontology property validation
    # --------------------------------------------------------

    @staticmethod
    def _valid_type(value, data_type: str) -> bool:
        if data_type == "string":
            return isinstance(value, str)

        if data_type == "integer":
            return type(value) is int

        if data_type == "float":
            return type(value) in (int, float)

        if data_type == "boolean":
            return type(value) is bool

        if data_type == "date":
            if not isinstance(value, str):
                return False

            try:
                return date.fromisoformat(value).isoformat() == value
            except ValueError:
                return False

        if data_type == "datetime":
            if not isinstance(value, str):
                return False

            try:
                datetime.fromisoformat(value)
                return True
            except ValueError:
                return False

        if data_type.endswith("_list"):
            if not isinstance(value, list):
                return False

            item_type = data_type.removesuffix("_list")

            return all(
                ExtractionService._valid_type(
                    item, item_type
                )
                for item in value
            )

        return False

    def _validate_properties(
        self,
        properties: dict,
        definitions,
    ):
        allowed = {
            definition.name: definition
            for definition in definitions
        }

        unknown = set(properties) - set(allowed)

        if unknown:
            raise ValueError(
                f"Unknown properties: {sorted(unknown)}"
            )

        for name, definition in allowed.items():
            value = properties.get(name)

            if value is None:
                if definition.required:
                    raise ValueError(
                        f"Missing required property: {name}"
                    )
                continue

            if not self._valid_type(
                value,
                definition.data_type.value,
            ):
                raise ValueError(
                    f"Invalid data type for {name}: "
                    f"expected {definition.data_type.value}"
                )

            if definition.required and (
                isinstance(value, str)
                and not value.strip()
            ):
                raise ValueError(
                    f"Empty required property: {name}"
                )

            if definition.allowed_values:
                values = (
                    value
                    if isinstance(value, list)
                    else [value]
                )

                if any(
                    item not in definition.allowed_values
                    for item in values
                ):
                    raise ValueError(
                        f"Invalid allowed value for {name}"
                    )

    # --------------------------------------------------------
    # Deterministic entity identity
    # --------------------------------------------------------

    def _entity_id(
        self,
        entity_type: str,
        properties: dict,
        definition,
    ) -> str:

        for rule in definition.identity_rules:
            keys = rule.key_properties

            if not all(
                properties.get(key) is not None
                and properties.get(key) != ""
                for key in keys
            ):
                continue

            identity = {}

            for key in keys:
                value = properties[key]

                if isinstance(value, str):
                    value = self._normalize(value)

                    if not rule.case_sensitive:
                        value = value.casefold()

                identity[key] = value

            return self._hash({
                "entity_type": entity_type,
                "identity": identity,
            })

        raise ValueError(
            f"No complete identity rule for {entity_type}"
        )

    # --------------------------------------------------------
    # Merge source evidence
    # --------------------------------------------------------

    def _merge_evidence(self, existing, incoming):
        records = {}

        for evidence in [*existing, *incoming]:
            records[self._hash(evidence)] = evidence

        return list(records.values())

    @staticmethod
    def _build_observation_key(properties: dict) -> str:
        fields = (
            "subject_key",
            "metric_key",
            "period_key",
            "context_key",
            "source_document_id",
            "source_content_hash",
            "occurrence_locator",
        )

        components = []

        for field in fields:
            value = properties.get(field)

            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Missing or invalid Observation "
                    f"identity component: {field}"
                )

            components.append(value)

        return json.dumps(
            components,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

    def _prepare_properties(
        self,
        properties: dict,
        definitions,
        evidence: list[dict],
    ) -> dict:

        properties = dict(properties)

        # Evidence references are generated by Python,
        # rather than duplicated manually by the LLM.
        if any(
            definition.name == "evidence_refs"
            for definition in definitions
        ):
            properties["evidence_refs"] = [
                json.dumps(
                    item,
                    sort_keys=True,
                    ensure_ascii=False,
                )
                for item in evidence
            ]

        return properties

    def _merge_properties(self, existing, incoming):
        merged = dict(existing)

        for key, value in incoming.items():
            if value is None:
                continue

            if merged.get(key) is None:
                merged[key] = value

            elif isinstance(value, list) and isinstance(
                merged[key], list
            ):
                merged[key] = list(
                    dict.fromkeys([*merged[key], *value])
                )

            elif merged[key] != value:
                if (
                    isinstance(merged[key], str)
                    and isinstance(value, str)
                    and self._normalize(merged[key]).casefold()
                    == self._normalize(value).casefold()
                ):
                    continue

                raise ValueError(
                    f"Conflicting property: {key}"
                )

        return merged

    # --------------------------------------------------------
    # Ontology gap storage
    # --------------------------------------------------------

    def _save_gaps(self, submission, cache):
        records = self._load(self.gaps_path)
        saved = 0
        errors = []

        for gap in submission.ontology_gaps:
            try:
                for evidence in gap.evidence:
                    self._verify_evidence(
                        evidence,
                        submission.document_id,
                        submission.content_hash,
                        cache,
                    )

                record = gap.model_dump(mode="json")

                record["document_id"] = (
                    submission.document_id
                )
                record["content_hash"] = (
                    submission.content_hash
                )
                record["ontology_version"] = (
                    submission.ontology_version
                )

                gap_id = self._hash(record)

                if gap_id not in records:
                    records[gap_id] = record
                    saved += 1

            except ValueError as error:
                errors.append(str(error))

        self._save(self.gaps_path, records)

        return saved, errors

    # --------------------------------------------------------
    # Save entities
    # --------------------------------------------------------

    def save_entities(
        self,
        submission: EntitySubmission,
    ) -> dict:

        ontology = self._get_ontology(
            submission.ontology_version
        )
        self._check_document(submission)

        definitions = {
            item.name: item
            for item in ontology.entity_types
        }

        records = self._load(self.entities_path)
        cache = {}

        accepted = []
        errors = []

        for entity in submission.entities:
            try:
                definition = definitions.get(
                    entity.entity_type
                )

                if definition is None:
                    raise ValueError(
                        f"Unknown entity type: "
                        f"{entity.entity_type}"
                    )

                if not entity.name.strip():
                    raise ValueError("Entity name is empty.")

                for evidence in entity.evidence:
                    self._verify_evidence(
                        evidence,
                        submission.document_id,
                        submission.content_hash,
                        cache,
                    )

                evidence_records = [
                    item.model_dump(mode="json")
                    for item in entity.evidence
                ]

                properties = self._prepare_properties(
                    entity.properties,
                    definition.properties,
                    evidence_records,
                )

                if entity.entity_type == "Observation":
                    if (
                        properties.get("source_document_id")
                        != submission.document_id
                    ):
                        raise ValueError(
                            "Observation source document mismatch."
                        )

                    if (
                        properties.get("source_content_hash")
                        != submission.content_hash
                    ):
                        raise ValueError(
                            "Observation source content hash mismatch."
                        )

                    properties["observation_key"] = (
                        self._build_observation_key(properties)
                    )

                self._validate_properties(
                    properties,
                    definition.properties,
                )

                entity_id = self._entity_id(
                    entity.entity_type,
                    properties,
                    definition,
                )

                existing = records.get(entity_id)

                if existing:
                    properties = self._merge_properties(
                        existing["properties"],
                        properties,
                    )

                    evidence_records = self._merge_evidence(
                        existing["evidence"],
                        evidence_records,
                    )

                records[entity_id] = {
                    "entity_id": entity_id,
                    "entity_type": entity.entity_type,
                    "name": (
                        existing["name"]
                        if existing
                        else entity.name
                    ),
                    "properties": properties,
                    "evidence": evidence_records,
                    "ontology_version": ontology.version,
                }

                accepted.append({
                    "entity_id": entity_id,
                    "entity_type": entity.entity_type,
                    "name": entity.name,
                    "action": (
                        "merged" if existing else "created"
                    ),
                })

            except ValueError as error:
                errors.append({
                    "entity_type": entity.entity_type,
                    "name": entity.name,
                    "error": str(error),
                })

        self._save(self.entities_path, records)

        gaps_saved, gap_errors = self._save_gaps(
            submission, cache
        )

        return {
            "document_id": submission.document_id,
            "ontology_version": ontology.version,
            "received": len(submission.entities),
            "accepted": len(accepted),
            "skipped": len(errors),
            "entities": accepted,
            "errors": errors,
            "ontology_gaps_saved": gaps_saved,
            "ontology_gap_errors": gap_errors,
        }

    # --------------------------------------------------------
    # Retrieve entities
    # --------------------------------------------------------

    def get_entities(
        self,
        entity_type: str | None = None,
        document_id: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> dict:

        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("Invalid pagination.")

        records = list(
            self._load(self.entities_path).values()
        )

        if entity_type:
            records = [
                item for item in records
                if item["entity_type"] == entity_type
            ]

        if document_id:
            records = [
                item for item in records
                if any(
                    evidence["document_id"] == document_id
                    for evidence in item["evidence"]
                )
            ]

        records.sort(
            key=lambda item: (
                item["entity_type"],
                item["name"],
                item["entity_id"],
            )
        )

        selected = records[offset:offset + limit]

        # Compact results for the LLM context window.
        results = []

        for item in selected:
            properties = {
                key: value
                for key, value in item["properties"].items()
                if key != "evidence_refs"
            }

            results.append({
                "entity_id": item["entity_id"],
                "entity_type": item["entity_type"],
                "name": item["name"],
                "properties": properties,
                "evidence_count": len(item["evidence"]),
            })

        return {
            "total": len(records),
            "offset": offset,
            "returned": len(results),
            "next_offset": (
                offset + limit
                if offset + limit < len(records)
                else None
            ),
            "entities": results,
        }

    # --------------------------------------------------------
    # Save relationships
    # --------------------------------------------------------

    def save_relationships(
        self,
        submission: RelationshipSubmission,
    ) -> dict:

        ontology = self._get_ontology(
            submission.ontology_version
        )
        self._check_document(submission)

        definitions = {
            item.name: item
            for item in ontology.relationship_types
        }

        entities = self._load(self.entities_path)
        records = self._load(self.relationships_path)

        cache = {}
        accepted = []
        errors = []

        for relationship in submission.relationships:
            try:
                definition = definitions.get(
                    relationship.relationship_type
                )

                if definition is None:
                    raise ValueError(
                        "Unknown relationship type."
                    )

                source = entities.get(
                    relationship.source_entity_id
                )
                target = entities.get(
                    relationship.target_entity_id
                )

                if source is None or target is None:
                    raise ValueError(
                        "Relationship endpoint not found."
                    )

                is_self = (
                    relationship.source_entity_id
                    == relationship.target_entity_id
                )

                permitted = any(
                    constraint.source_entity_type
                    == source["entity_type"]
                    and constraint.target_entity_type
                    == target["entity_type"]
                    and (
                        not is_self
                        or constraint.allow_self_relationship
                    )
                    for constraint in definition.constraints
                )

                if not permitted:
                    raise ValueError(
                        "Relationship endpoints violate "
                        "the approved ontology."
                    )

                for evidence in relationship.evidence:
                    self._verify_evidence(
                        evidence,
                        submission.document_id,
                        submission.content_hash,
                        cache,
                    )

                evidence_records = [
                    item.model_dump(mode="json")
                    for item in relationship.evidence
                ]

                properties = self._prepare_properties(
                    relationship.properties,
                    definition.properties,
                    evidence_records,
                )

                self._validate_properties(
                    properties,
                    definition.properties,
                )

                relationship_id = self._hash({
                    "relationship_type":
                        relationship.relationship_type,
                    "source_entity_id":
                        relationship.source_entity_id,
                    "target_entity_id":
                        relationship.target_entity_id,
                    "document_id": submission.document_id,
                    "content_hash": submission.content_hash,
                    "properties": {
                        key: value
                        for key, value in properties.items()
                        if key != "evidence_refs"
                    },
                })

                existing = records.get(relationship_id)

                if existing:
                    evidence_records = self._merge_evidence(
                        existing["evidence"],
                        evidence_records,
                    )

                    properties = self._prepare_properties(
                        properties,
                        definition.properties,
                        evidence_records,
                    )

                records[relationship_id] = {
                    "relationship_id": relationship_id,
                    "relationship_type":
                        relationship.relationship_type,
                    "source_entity_id":
                        relationship.source_entity_id,
                    "target_entity_id":
                        relationship.target_entity_id,
                    "properties": properties,
                    "evidence": evidence_records,
                    "ontology_version": ontology.version,
                }

                accepted.append({
                    "relationship_id": relationship_id,
                    "relationship_type":
                        relationship.relationship_type,
                    "action": (
                        "merged" if existing else "created"
                    ),
                })

            except ValueError as error:
                errors.append({
                    "relationship_type":
                        relationship.relationship_type,
                    "source_entity_id":
                        relationship.source_entity_id,
                    "target_entity_id":
                        relationship.target_entity_id,
                    "error": str(error),
                })

        self._save(self.relationships_path, records)

        gaps_saved, gap_errors = self._save_gaps(
            submission, cache
        )

        return {
            "received": len(submission.relationships),
            "accepted": len(accepted),
            "skipped": len(errors),
            "relationships": accepted,
            "errors": errors,
            "ontology_gaps_saved": gaps_saved,
            "ontology_gap_errors": gap_errors,
        }

    # --------------------------------------------------------
    # Extraction statistics
    # --------------------------------------------------------

    def get_statistics(self) -> dict:
        entities = self._load(self.entities_path)
        relationships = self._load(
            self.relationships_path
        )
        gaps = self._load(self.gaps_path)

        entity_counts = {}
        relationship_counts = {}

        for item in entities.values():
            name = item["entity_type"]
            entity_counts[name] = (
                entity_counts.get(name, 0) + 1
            )

        for item in relationships.values():
            name = item["relationship_type"]
            relationship_counts[name] = (
                relationship_counts.get(name, 0) + 1
            )

        ontology = self.ontology_manager.get_active()

        return {
            "active_ontology_version": (
                ontology.version if ontology else None
            ),
            "total_entities": len(entities),
            "total_relationships": len(relationships),
            "total_ontology_gaps": len(gaps),
            "entities_by_type": entity_counts,
            "relationships_by_type": relationship_counts,
        }
