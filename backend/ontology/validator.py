
from __future__ import annotations

import math
import re
import unicodedata

from collections import Counter
from datetime import date, datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

from backend.ontology.models import (
    OntologyDefinition,
    OntologyEvidence,
    PropertyDataType,
    PropertyDefinition,
)

from backend.ontology.content_preparation import (
    OntologyContentPreparation,
    ContentPreparationError,
)


# ============================================================
# Validation result models
# ============================================================


class ValidationSeverity(str, Enum):

    ERROR = "error"
    WARNING = "warning"


class OntologyValidationIssue(BaseModel):

    code: str
    message: str
    location: str

    severity: ValidationSeverity = (
        ValidationSeverity.ERROR
    )


class OntologyValidationResult(BaseModel):

    ontology_id: str
    ontology_version: str

    valid: bool

    error_count: int = 0
    warning_count: int = 0

    evidence_checked: int = 0
    evidence_verified: int = 0

    issues: list[OntologyValidationIssue] = Field(
        default_factory=list
    )

    validated_at: datetime = Field(
        default_factory=lambda: datetime.now(
            timezone.utc
        )
    )


# ============================================================
# Ontology validator
# ============================================================


class OntologyValidator:

    def __init__(
        self,
        content: OntologyContentPreparation | None = None,
    ):

        self.content = (
            content or OntologyContentPreparation()
        )

    # ========================================================
    # Shared helpers
    # ========================================================

    @staticmethod
    def _issue(
        issues: list[OntologyValidationIssue],
        code: str,
        message: str,
        location: str,
        severity: ValidationSeverity = (
            ValidationSeverity.ERROR
        ),
    ) -> None:

        issues.append(
            OntologyValidationIssue(
                code=code,
                message=message,
                location=location,
                severity=severity,
            )
        )

    @staticmethod
    def _duplicates(
        values: list[str],
    ) -> list[str]:

        return sorted(
            value
            for value, count in Counter(values).items()
            if count > 1
        )

    @staticmethod
    def _normalize_text(value: str) -> str:

        value = unicodedata.normalize(
            "NFKC",
            value,
        )

        return re.sub(
            r"\s+",
            " ",
            value,
        ).strip()

    # ========================================================
    # Property validation
    # ========================================================

    @staticmethod
    def _matches_data_type(
        value,
        data_type: PropertyDataType,
    ) -> bool:

        if data_type == PropertyDataType.STRING:

            return isinstance(value, str)

        if data_type == PropertyDataType.INTEGER:

            return type(value) is int

        if data_type == PropertyDataType.FLOAT:

            return (
                type(value) in {int, float}
                and math.isfinite(value)
            )

        if data_type == PropertyDataType.BOOLEAN:

            return type(value) is bool

        if data_type == PropertyDataType.DATE:

            if not isinstance(value, str):
                return False

            try:
                date.fromisoformat(value)
                return True

            except ValueError:
                return False

        if data_type == PropertyDataType.DATETIME:

            if not isinstance(value, str):
                return False

            try:
                datetime.fromisoformat(value)
                return True

            except ValueError:
                return False

        # For list properties, examples and allowed
        # values represent individual list elements.

        element_types = {
            PropertyDataType.STRING_LIST:
                PropertyDataType.STRING,

            PropertyDataType.INTEGER_LIST:
                PropertyDataType.INTEGER,

            PropertyDataType.FLOAT_LIST:
                PropertyDataType.FLOAT,
        }

        if data_type in element_types:

            return OntologyValidator._matches_data_type(
                value,
                element_types[data_type],
            )

        return False

    def _validate_properties(
        self,
        properties: list[PropertyDefinition],
        location: str,
        issues: list[OntologyValidationIssue],
    ) -> None:

        duplicates = self._duplicates([
            prop.name
            for prop in properties
        ])

        for name in duplicates:

            self._issue(
                issues,
                "DUPLICATE_PROPERTY",
                f"Duplicate property: {name}",
                location,
            )

        for prop in properties:

            prop_location = (
                f"{location}.properties.{prop.name}"
            )

            for value in (
                prop.allowed_values + prop.examples
            ):

                if not self._matches_data_type(
                    value,
                    prop.data_type,
                ):

                    self._issue(
                        issues,
                        "INVALID_PROPERTY_VALUE",
                        (
                            f"Value {value!r} is incompatible "
                            f"with {prop.data_type.value}"
                        ),
                        prop_location,
                    )

            if prop.allowed_values:

                for example in prop.examples:

                    if example not in prop.allowed_values:

                        self._issue(
                            issues,
                            "EXAMPLE_NOT_ALLOWED",
                            (
                                f"Example {example!r} is not "
                                "in allowed_values"
                            ),
                            prop_location,
                        )

    # ========================================================
    # Entity validation
    # ========================================================

    def _validate_entities(
        self,
        ontology: OntologyDefinition,
        issues: list[OntologyValidationIssue],
    ) -> None:

        duplicates = self._duplicates([
            entity.name
            for entity in ontology.entity_types
        ])

        for name in duplicates:

            self._issue(
                issues,
                "DUPLICATE_ENTITY_TYPE",
                f"Duplicate entity type: {name}",
                "entity_types",
            )

        for entity in ontology.entity_types:

            location = f"entity_types.{entity.name}"

            self._validate_properties(
                entity.properties,
                location,
                issues,
            )

            properties = {
                prop.name: prop
                for prop in entity.properties
            }

            identity_keys = set()

            for index, rule in enumerate(
                entity.identity_rules
            ):

                rule_location = (
                    f"{location}.identity_rules.{index}"
                )

                key = tuple(
                    sorted(rule.key_properties)
                )

                if key in identity_keys:

                    self._issue(
                        issues,
                        "DUPLICATE_IDENTITY_RULE",
                        "Duplicate identity rule",
                        rule_location,
                    )

                identity_keys.add(key)

                if self._duplicates(
                    rule.key_properties
                ):

                    self._issue(
                        issues,
                        "DUPLICATE_IDENTITY_PROPERTY",
                        "Identity rule repeats a property",
                        rule_location,
                    )

                for property_name in rule.key_properties:

                    if property_name not in properties:

                        self._issue(
                            issues,
                            "UNKNOWN_IDENTITY_PROPERTY",
                            (
                                f"Identity property "
                                f"{property_name} does not exist"
                            ),
                            rule_location,
                        )

                        continue

                    prop = properties[property_name]

                    if prop.data_type in {
                        PropertyDataType.FLOAT,
                        PropertyDataType.STRING_LIST,
                        PropertyDataType.INTEGER_LIST,
                        PropertyDataType.FLOAT_LIST,
                    }:

                        self._issue(
                            issues,
                            "UNSTABLE_IDENTITY_PROPERTY",
                            (
                                f"{property_name} uses an "
                                "unsuitable identity data type"
                            ),
                            rule_location,
                        )

            if not any(
                all(
                    name in properties
                    and properties[name].required
                    for name in rule.key_properties
                )
                for rule in entity.identity_rules
            ):

                self._issue(
                    issues,
                    "OPTIONAL_IDENTITY_PROPERTIES",
                    (
                        "No identity rule consists entirely "
                        "of required properties. Some entities "
                        "may lack a resolvable identity."
                    ),
                    location,
                    ValidationSeverity.WARNING,
                )

    # ========================================================
    # Relationship validation
    # ========================================================

    def _validate_relationships(
        self,
        ontology: OntologyDefinition,
        issues: list[OntologyValidationIssue],
    ) -> None:

        entity_names = {
            entity.name
            for entity in ontology.entity_types
        }

        duplicates = self._duplicates([
            relationship.name
            for relationship in ontology.relationship_types
        ])

        for name in duplicates:

            self._issue(
                issues,
                "DUPLICATE_RELATIONSHIP_TYPE",
                f"Duplicate relationship type: {name}",
                "relationship_types",
            )

        for relationship in ontology.relationship_types:

            location = (
                f"relationship_types.{relationship.name}"
            )

            self._validate_properties(
                relationship.properties,
                location,
                issues,
            )

            seen_constraints = set()

            for index, constraint in enumerate(
                relationship.constraints
            ):

                constraint_location = (
                    f"{location}.constraints.{index}"
                )

                source = constraint.source_entity_type
                target = constraint.target_entity_type

                if source not in entity_names:

                    self._issue(
                        issues,
                        "UNKNOWN_SOURCE_ENTITY_TYPE",
                        f"Unknown source entity type: {source}",
                        constraint_location,
                    )

                if target not in entity_names:

                    self._issue(
                        issues,
                        "UNKNOWN_TARGET_ENTITY_TYPE",
                        f"Unknown target entity type: {target}",
                        constraint_location,
                    )

                key = (source, target)

                if key in seen_constraints:

                    self._issue(
                        issues,
                        "DUPLICATE_RELATIONSHIP_CONSTRAINT",
                        (
                            f"Duplicate constraint: "
                            f"{source} -> {target}"
                        ),
                        constraint_location,
                    )

                seen_constraints.add(key)

                if (
                    constraint.allow_self_relationship
                    and source != target
                ):

                    self._issue(
                        issues,
                        "INVALID_SELF_RELATIONSHIP",
                        (
                            "Self relationships require "
                            "matching endpoint entity types"
                        ),
                        constraint_location,
                    )

    # ========================================================
    # Competency question validation
    # ========================================================

    def _validate_questions(
        self,
        ontology: OntologyDefinition,
        issues: list[OntologyValidationIssue],
    ) -> None:

        entity_names = {
            entity.name
            for entity in ontology.entity_types
        }

        relationship_names = {
            relationship.name
            for relationship in ontology.relationship_types
        }

        for question_id in self._duplicates([
            question.question_id
            for question in ontology.competency_questions
        ]):

            self._issue(
                issues,
                "DUPLICATE_QUESTION_ID",
                f"Duplicate question ID: {question_id}",
                "competency_questions",
            )

        for question in ontology.competency_questions:

            location = (
                f"competency_questions."
                f"{question.question_id}"
            )

            for entity_type in question.required_entity_types:

                if entity_type not in entity_names:

                    self._issue(
                        issues,
                        "UNKNOWN_QUESTION_ENTITY_TYPE",
                        f"Unknown entity type: {entity_type}",
                        location,
                    )

            for relationship_type in (
                question.required_relationship_types
            ):

                if relationship_type not in relationship_names:

                    self._issue(
                        issues,
                        "UNKNOWN_QUESTION_RELATIONSHIP",
                        (
                            f"Unknown relationship type: "
                            f"{relationship_type}"
                        ),
                        location,
                    )

            if not question.required_entity_types:

                self._issue(
                    issues,
                    "QUESTION_WITHOUT_ENTITY_TYPES",
                    "Question has no required entity types",
                    location,
                    ValidationSeverity.WARNING,
                )

            if (
                question.reasoning_type == "multi_hop"
                and not question.required_relationship_types
            ):

                self._issue(
                    issues,
                    "MULTI_HOP_WITHOUT_RELATIONSHIPS",
                    "Multi-hop question has no relationships",
                    location,
                )

    # ========================================================
    # Collect all ontology evidence
    # ========================================================

    @staticmethod
    def _collect_evidence(
        ontology: OntologyDefinition,
    ) -> list[tuple[str, OntologyEvidence]]:

        collected = []

        def add(location, evidence):

            for index, item in enumerate(evidence):

                collected.append((
                    f"{location}.evidence.{index}",
                    item,
                ))

        for entity in ontology.entity_types:

            location = f"entity_types.{entity.name}"

            add(location, entity.evidence)

            for prop in entity.properties:

                add(
                    f"{location}.properties.{prop.name}",
                    prop.evidence,
                )

        for relationship in ontology.relationship_types:

            location = (
                f"relationship_types.{relationship.name}"
            )

            add(location, relationship.evidence)

            for prop in relationship.properties:

                add(
                    f"{location}.properties.{prop.name}",
                    prop.evidence,
                )

        for question in ontology.competency_questions:

            add(
                f"competency_questions.{question.question_id}",
                question.evidence,
            )

        for change in ontology.changes:

            add(
                f"changes.{change.change_id}",
                change.evidence,
            )

        return collected

    # ========================================================
    # Source document validation
    # ========================================================

    def _validate_sources(
        self,
        ontology: OntologyDefinition,
        issues: list[OntologyValidationIssue],
    ) -> set[tuple[str, str]]:

        sources = set()

        for source in ontology.source_documents:

            location = (
                f"source_documents.{source.document_id}"
            )

            key = (
                source.document_id,
                source.content_hash,
            )

            if key in sources:

                self._issue(
                    issues,
                    "DUPLICATE_SOURCE_DOCUMENT",
                    "Source revision is listed more than once",
                    location,
                )

                continue

            sources.add(key)

            try:

                inventory = (
                    self.content.get_document_inventory(
                        source.document_id,
                        content_hash=source.content_hash,
                    )
                )

            except (ContentPreparationError, ValueError, OSError) as exc:

                self._issue(
                    issues,
                    "INVALID_SOURCE_DOCUMENT",
                    str(exc),
                    location,
                )

                continue

            if inventory["title"] != source.title:

                self._issue(
                    issues,
                    "SOURCE_TITLE_MISMATCH",
                    "Source title differs from stored metadata",
                    location,
                    ValidationSeverity.WARNING,
                )

            if inventory["source"] != source.source:

                self._issue(
                    issues,
                    "SOURCE_TYPE_MISMATCH",
                    "Source type differs from stored metadata",
                    location,
                )

        return sources

    # ========================================================
    # Evidence excerpt verification
    # ========================================================

    def _verify_excerpt(
        self,
        evidence: OntologyEvidence,
        stored: dict,
    ) -> bool:

        excerpt = self._normalize_text(
            evidence.excerpt
        )

        if not excerpt:
            return False

        if evidence.block_id:

            return excerpt in self._normalize_text(
                stored["text"]
            )

        # Table evidence must match an individual
        # usable cell, title, caption or footnote.
        #
        # Do not concatenate unrelated cells because
        # that could create misleading financial claims.

        candidates = [
            stored.get("title"),
            stored.get("caption"),
            *stored.get("footnotes", []),
        ]

        candidates.extend(
            cell["raw_text"]
            for cell in stored.get("cells", [])
            if cell["usable"]
            and cell["raw_text"]
        )

        return any(
            excerpt in self._normalize_text(candidate)
            for candidate in candidates
            if candidate
        )

    # ========================================================
    # Evidence validation
    # ========================================================

    def _validate_evidence(
        self,
        ontology: OntologyDefinition,
        sources: set[tuple[str, str]],
        issues: list[OntologyValidationIssue],
    ) -> tuple[int, int]:

        collected = self._collect_evidence(
            ontology
        )

        checked = 0
        verified = 0

        # Reuse evidence already loaded during this
        # validation operation.

        cache = {}

        for location, evidence in collected:

            checked += 1

            initial_issue_count = len(issues)

            source_key = (
                evidence.document_id,
                evidence.content_hash,
            )

            if source_key not in sources:

                self._issue(
                    issues,
                    "UNDECLARED_EVIDENCE_SOURCE",
                    "Evidence source is not declared",
                    location,
                )

                continue

            if bool(evidence.block_id) == bool(
                evidence.table_id
            ):

                self._issue(
                    issues,
                    "INVALID_EVIDENCE_LOCATOR",
                    "Provide exactly one block_id or table_id",
                    location,
                )

                continue

            key = (
                evidence.document_id,
                evidence.content_hash,
                evidence.block_id,
                evidence.table_id,
            )

            try:

                if key not in cache:

                    cache[key] = self.content.get_evidence(
                        document_id=evidence.document_id,
                        content_hash=evidence.content_hash,
                        block_id=evidence.block_id,
                        table_id=evidence.table_id,
                    )

                stored = cache[key]

            except (ContentPreparationError, ValueError, OSError) as exc:

                self._issue(
                    issues,
                    "EVIDENCE_NOT_FOUND",
                    str(exc),
                    location,
                )

                continue

            provenance = stored.get(
                "provenance",
                [],
            )

            pages = {
                reference.get("page_number")
                for reference in provenance
                if reference.get("page_number") is not None
            }

            if pages and evidence.page_number is None:

                self._issue(
                    issues,
                    "MISSING_EVIDENCE_PAGE",
                    "PDF evidence requires a page number",
                    location,
                )

            if (
                evidence.page_number is not None
                and evidence.page_number not in pages
            ):

                self._issue(
                    issues,
                    "EVIDENCE_PAGE_MISMATCH",
                    "Evidence page does not match provenance",
                    location,
                )

            if evidence.source_reference is not None:

                references = {
                    reference.get("source_reference")
                    for reference in provenance
                }

                if evidence.source_reference not in references:

                    self._issue(
                        issues,
                        "EVIDENCE_REFERENCE_MISMATCH",
                        "Source reference does not match",
                        location,
                    )

            if evidence.section_title is not None:

                sections = {
                    reference.get("section_title")
                    for reference in provenance
                }

                if evidence.section_title not in sections:

                    self._issue(
                        issues,
                        "EVIDENCE_SECTION_MISMATCH",
                        "Section title does not match provenance",
                        location,
                    )

            if not self._verify_excerpt(
                evidence,
                stored,
            ):

                self._issue(
                    issues,
                    "EVIDENCE_EXCERPT_NOT_FOUND",
                    (
                        "Excerpt does not match usable "
                        "stored source content"
                    ),
                    location,
                )

            if len(issues) == initial_issue_count:

                verified += 1

        return checked, verified

    # ========================================================
    # Complete validation
    # ========================================================

    def validate(
        self,
        ontology: OntologyDefinition,
    ) -> OntologyValidationResult:

        ontology = OntologyDefinition.model_validate(
            ontology.model_dump()
        )

        issues = []

        self._validate_entities(
            ontology,
            issues,
        )

        self._validate_relationships(
            ontology,
            issues,
        )

        self._validate_questions(
            ontology,
            issues,
        )

        sources = self._validate_sources(
            ontology,
            issues,
        )

        checked, verified = self._validate_evidence(
            ontology,
            sources,
            issues,
        )

        error_count = sum(
            issue.severity == ValidationSeverity.ERROR
            for issue in issues
        )

        warning_count = sum(
            issue.severity == ValidationSeverity.WARNING
            for issue in issues
        )

        return OntologyValidationResult(
            ontology_id=ontology.ontology_id,
            ontology_version=ontology.version,
            valid=error_count == 0,
            error_count=error_count,
            warning_count=warning_count,
            evidence_checked=checked,
            evidence_verified=verified,
            issues=issues,
        )
