
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


PropertyValue = (
    str | int | float | bool
    | list[str] | list[int] | list[float]
    | None
)


class ExtractionModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )


class Evidence(ExtractionModel):
    document_id: str
    content_hash: str

    block_id: str | None = None
    table_id: str | None = None

    page_number: int | None = Field(default=None, ge=1)
    row_index: int | None = Field(default=None, ge=0)
    column_index: int | None = Field(default=None, ge=0)

    excerpt: str = Field(min_length=1, max_length=4000)

    supported_properties: list[str] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_locator(self):
        if bool(self.block_id) == bool(self.table_id):
            raise ValueError(
                "Provide exactly one block_id or table_id."
            )

        if (self.row_index is None) != (
            self.column_index is None
        ):
            raise ValueError(
                "Provide both row and column coordinates."
            )

        if self.block_id and self.row_index is not None:
            raise ValueError(
                "Text evidence cannot have cell coordinates."
            )

        return self


class ExtractedEntity(ExtractionModel):
    entity_type: str
    name: str

    properties: dict[str, PropertyValue]

    evidence: list[Evidence] = Field(min_length=1)


class ExtractedRelationship(ExtractionModel):
    relationship_type: str

    source_entity_id: str
    target_entity_id: str

    properties: dict[str, PropertyValue] = Field(
        default_factory=dict
    )

    evidence: list[Evidence] = Field(min_length=1)


class OntologyGap(ExtractionModel):
    description: str
    suggested_change: str

    evidence: list[Evidence] = Field(min_length=1)


class EntitySubmission(ExtractionModel):
    document_id: str
    content_hash: str
    ontology_version: str

    entities: list[ExtractedEntity]

    ontology_gaps: list[OntologyGap] = Field(
        default_factory=list
    )


class RelationshipSubmission(ExtractionModel):
    document_id: str
    content_hash: str
    ontology_version: str

    relationships: list[ExtractedRelationship]

    ontology_gaps: list[OntologyGap] = Field(
        default_factory=list
    )
