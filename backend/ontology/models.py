from __future__ import annotations

import re

from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


# ============================================================
# Shared utilities
# ============================================================


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_id() -> str:
    return str(uuid4())


class OntologyModel(BaseModel):

    model_config = ConfigDict(extra="forbid")


# ============================================================
# Enumerations
# ============================================================


class OntologyStatus(str, Enum):

    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class PropertyDataType(str, Enum):

    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    STRING_LIST = "string_list"
    INTEGER_LIST = "integer_list"
    FLOAT_LIST = "float_list"


class Cardinality(str, Enum):

    ONE_TO_ONE = "one_to_one"
    ONE_TO_MANY = "one_to_many"
    MANY_TO_ONE = "many_to_one"
    MANY_TO_MANY = "many_to_many"


class ChangeType(str, Enum):

    ADD_ENTITY_TYPE = "add_entity_type"
    MODIFY_ENTITY_TYPE = "modify_entity_type"
    REMOVE_ENTITY_TYPE = "remove_entity_type"

    ADD_RELATIONSHIP_TYPE = "add_relationship_type"
    MODIFY_RELATIONSHIP_TYPE = "modify_relationship_type"
    REMOVE_RELATIONSHIP_TYPE = "remove_relationship_type"

    ADD_PROPERTY = "add_property"
    MODIFY_PROPERTY = "modify_property"
    REMOVE_PROPERTY = "remove_property"

    MODIFY_CONSTRAINT = "modify_constraint"
    MODIFY_IDENTITY_RULE = "modify_identity_rule"


# ============================================================
# Source evidence
# ============================================================


class OntologyEvidence(OntologyModel):

    document_id: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    content_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    page_number: int | None = Field(
        default=None,
        ge=1,
    )

    section_title: str | None = None

    source_reference: str | None = None

    block_id: str | None = None

    table_id: str | None = None

    excerpt: str = Field(
        min_length=1,
        max_length=4000,
    )

    justification: str = Field(
        min_length=1,
        max_length=4000,
    )

    @model_validator(mode="after")
    def validate_source_locator(self):

        if not self.block_id and not self.table_id:
            raise ValueError(
                "Evidence must identify a text block "
                "or table."
            )

        return self


class OntologySourceDocument(OntologyModel):

    document_id: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    content_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    title: str = Field(min_length=1)

    source: str = Field(min_length=1)


# ============================================================
# Property definitions
# ============================================================


class PropertyDefinition(OntologyModel):

    name: str = Field(
        pattern=r"^[a-z][a-z0-9_]*$"
    )

    description: str = Field(min_length=1)

    data_type: PropertyDataType

    required: bool = False

    allowed_values: list[
        str | int | float | bool
    ] = Field(default_factory=list)

    examples: list[
        str | int | float | bool
    ] = Field(default_factory=list)

    unit: str | None = None

    evidence: list[OntologyEvidence] = Field(
        default_factory=list
    )


# ============================================================
# Entity identity
# ============================================================


class IdentityRule(OntologyModel):

    key_properties: list[str] = Field(
        min_length=1
    )

    description: str = Field(min_length=1)

    case_sensitive: bool = False


# ============================================================
# Entity type definitions
# ============================================================


class EntityTypeDefinition(OntologyModel):

    name: str = Field(
        pattern=r"^[A-Z][A-Za-z0-9]*$"
    )

    description: str = Field(min_length=1)

    aliases: list[str] = Field(
        default_factory=list
    )

    properties: list[PropertyDefinition] = Field(
        default_factory=list
    )

    identity_rules: list[IdentityRule] = Field(
        min_length=1
    )

    examples: list[str] = Field(
        default_factory=list
    )

    extraction_guidance: str = Field(
        min_length=1
    )

    evidence: list[OntologyEvidence] = Field(
        min_length=1
    )


# ============================================================
# Relationship constraints
# ============================================================


class RelationshipConstraint(OntologyModel):

    source_entity_type: str = Field(
        pattern=r"^[A-Z][A-Za-z0-9]*$"
    )

    target_entity_type: str = Field(
        pattern=r"^[A-Z][A-Za-z0-9]*$"
    )

    cardinality: Cardinality = (
        Cardinality.MANY_TO_MANY
    )

    allow_self_relationship: bool = False


# ============================================================
# Relationship type definitions
# ============================================================


class RelationshipTypeDefinition(OntologyModel):

    name: str = Field(
        pattern=r"^[A-Z][A-Z0-9_]*$"
    )

    description: str = Field(min_length=1)

    constraints: list[
        RelationshipConstraint
    ] = Field(min_length=1)

    properties: list[PropertyDefinition] = Field(
        default_factory=list
    )

    extraction_guidance: str = Field(
        min_length=1
    )

    evidence: list[OntologyEvidence] = Field(
        min_length=1
    )


# ============================================================
# Competency questions
# ============================================================


class CompetencyQuestion(OntologyModel):

    question_id: str = Field(
        default_factory=generate_id
    )

    question: str = Field(min_length=1)

    description: str = Field(min_length=1)

    required_entity_types: list[str] = Field(
        default_factory=list
    )

    required_relationship_types: list[str] = Field(
        default_factory=list
    )

    reasoning_type: Literal[
        "direct_lookup",
        "multi_hop",
        "temporal",
        "comparison",
        "aggregation",
        "dependency",
        "risk_analysis",
    ]

    evidence: list[OntologyEvidence] = Field(
        default_factory=list
    )


# ============================================================
# Ontology evolution
# ============================================================


class OntologyChange(OntologyModel):

    change_id: str = Field(
        default_factory=generate_id
    )

    change_type: ChangeType

    target: str = Field(min_length=1)

    description: str = Field(min_length=1)

    reason: str = Field(min_length=1)

    breaking_change: bool = False

    migration_required: bool = False

    migration_notes: str | None = None

    evidence: list[OntologyEvidence] = Field(
        min_length=1
    )

    created_at: datetime = Field(
        default_factory=utc_now
    )


# ============================================================
# Human approval
# ============================================================


class OntologyApproval(OntologyModel):

    approved_by: str = Field(min_length=1)

    approved_at: datetime = Field(
        default_factory=utc_now
    )

    notes: str | None = None


# ============================================================
# Complete ontology definition
# ============================================================


class OntologyDefinition(OntologyModel):

    schema_version: Literal["1.0.0"] = "1.0.0"

    ontology_id: str = Field(
        default_factory=generate_id
    )

    name: str = Field(min_length=1)

    version: str = Field(
        pattern=r"^(0|[1-9]\d*)\."
                r"(0|[1-9]\d*)\."
                r"(0|[1-9]\d*)$"
    )

    parent_version: str | None = None

    domain: str = Field(min_length=1)

    description: str = Field(min_length=1)

    scope: str = Field(min_length=1)

    status: OntologyStatus = (
        OntologyStatus.PROPOSED
    )

    source_documents: list[
        OntologySourceDocument
    ] = Field(min_length=1)

    entity_types: list[
        EntityTypeDefinition
    ] = Field(min_length=1)

    relationship_types: list[
        RelationshipTypeDefinition
    ] = Field(min_length=1)

    competency_questions: list[
        CompetencyQuestion
    ] = Field(min_length=1)

    changes: list[OntologyChange] = Field(
        default_factory=list
    )

    approval: OntologyApproval | None = None

    created_at: datetime = Field(
        default_factory=utc_now
    )

    updated_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_lifecycle(self):

        if self.parent_version is not None:

            if not re.fullmatch(
                r"(0|[1-9]\d*)\."
                r"(0|[1-9]\d*)\."
                r"(0|[1-9]\d*)",
                self.parent_version,
            ):
                raise ValueError(
                    "Invalid parent ontology version."
                )

            current = tuple(
                map(int, self.version.split("."))
            )

            parent = tuple(
                map(int, self.parent_version.split("."))
            )

            if current <= parent:
                raise ValueError(
                    "Ontology version must be newer "
                    "than its parent version."
                )

            if not self.changes:
                raise ValueError(
                    "An evolved ontology must include "
                    "a change history."
                )

        if self.status in {
            OntologyStatus.APPROVED,
            OntologyStatus.SUPERSEDED,
        } and self.approval is None:

            raise ValueError(
                "Approved ontologies require "
                "human approval metadata."
            )

        if self.status in {
            OntologyStatus.PROPOSED,
            OntologyStatus.REJECTED,
        } and self.approval is not None:

            raise ValueError(
                "Unapproved ontologies cannot contain "
                "approval metadata."
            )

        return self
    
class OntologyExtension(OntologyModel):

    base_version: str

    new_version: str

    entity_types: list[EntityTypeDefinition] = Field(
        default_factory=list
    )

    relationship_types: list[RelationshipTypeDefinition] = Field(
        default_factory=list
    )

    source_documents: list[OntologySourceDocument] = Field(
        default_factory=list
    )

    competency_questions: list[CompetencyQuestion] = Field(
        default_factory=list
    )

    changes: list[OntologyChange] = Field(
        min_length=1
    )
