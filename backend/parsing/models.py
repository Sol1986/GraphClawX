
from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)

from backend.acquisition.models import (
    FinancialDocument,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ============================================================
# Enumerations
# ============================================================


class ExtractionMethod(StrEnum):
    DOCLING = "docling"
    OPENCLAW_VISION = "openclaw_vision"
    PYMUPDF = "pymupdf"
    HTML_NATIVE = "html_native"
    MANUAL = "manual"


class ParsingStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class TableQualityStatus(StrEnum):
    UNVALIDATED = "unvalidated"
    PASSED = "passed"
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERED = "recovered"
    QUARANTINED = "quarantined"


class TextBlockType(StrEnum):
    TITLE = "title"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    OTHER = "other"


class CoordinateOrigin(StrEnum):
    TOP_LEFT = "top_left"
    BOTTOM_LEFT = "bottom_left"


class CellShading(StrEnum):
    SHADED = "shaded"
    UNSHADED = "unshaded"
    UNKNOWN = "unknown"


# ============================================================
# Source provenance
# ============================================================


class BoundingBox(BaseModel):
    left: float
    top: float
    right: float
    bottom: float

    coordinate_origin: CoordinateOrigin = (
        CoordinateOrigin.TOP_LEFT
    )

    @model_validator(mode="after")
    def validate_coordinates(self) -> BoundingBox:

        if self.left > self.right:
            raise ValueError(
                "Left coordinate exceeds right coordinate"
            )

        if self.coordinate_origin == CoordinateOrigin.TOP_LEFT:
            if self.top > self.bottom:
                raise ValueError(
                    "Top coordinate exceeds bottom coordinate"
                )

        elif self.coordinate_origin == CoordinateOrigin.BOTTOM_LEFT:
            if self.bottom > self.top:
                raise ValueError(
                    "Bottom coordinate exceeds top coordinate"
                )

        return self


class SourceProvenance(BaseModel):
    document_id: str
    content_hash: str

    # PDF pages use one-based numbering.
    # HTML documents may not have page numbers.
    page_number: int | None = Field(
        default=None,
        ge=1,
    )

    section_title: str | None = None
    section_anchor: str | None = None
    source_reference: str | None = None

    bounding_box: BoundingBox | None = None


# ============================================================
# Text blocks
# ============================================================


class TextBlock(BaseModel):
    block_id: str

    block_type: TextBlockType
    text: str

    sequence_index: int = Field(ge=0)

    heading_level: int | None = Field(
        default=None,
        ge=1,
    )

    section_path: list[str] = Field(
        default_factory=list
    )

    provenance: list[SourceProvenance] = Field(
        min_length=1
    )

    extraction_method: ExtractionMethod = (
        ExtractionMethod.DOCLING
    )


# ============================================================
# Table cells
# ============================================================


class TableCell(BaseModel):
    # Zero-based row and column positions.
    row_index: int = Field(ge=0)
    column_index: int = Field(ge=0)

    raw_text: str | None = None

    row_span: int = Field(default=1, ge=1)
    column_span: int = Field(default=1, ge=1)

    is_column_header: bool = False
    is_row_header: bool = False

    shading: CellShading = CellShading.UNKNOWN

    uncertain: bool = False

    provenance: list[SourceProvenance] = Field(
        default_factory=list
    )


# ============================================================
# Table quality assessment
# ============================================================


class TableQualityIssue(BaseModel):
    code: str
    message: str

    row_index: int | None = Field(
        default=None,
        ge=0,
    )

    column_index: int | None = Field(
        default=None,
        ge=0,
    )

    requires_recovery: bool = False


class TableQualityAssessment(BaseModel):
    status: TableQualityStatus = (
        TableQualityStatus.UNVALIDATED
    )

    issues: list[TableQualityIssue] = Field(
        default_factory=list
    )

    validated_at: datetime | None = None


# ============================================================
# Parsed tables
# ============================================================


class ParsedTable(BaseModel):
    table_id: str

    title: str | None = None
    caption: str | None = None
    table_identifier: str | None = None

    sequence_index: int = Field(ge=0)

    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)

    cells: list[TableCell] = Field(
        default_factory=list
    )

    footnotes: list[str] = Field(
        default_factory=list
    )

    section_path: list[str] = Field(
        default_factory=list
    )

    provenance: list[SourceProvenance] = Field(
        min_length=1
    )

    extraction_method: ExtractionMethod = (
        ExtractionMethod.DOCLING
    )

    quality: TableQualityAssessment = Field(
        default_factory=TableQualityAssessment
    )

    image_path: str | None = None

    @model_validator(mode="after")
    def validate_table_structure(self) -> ParsedTable:

        occupied_positions = set()

        for cell in self.cells:

            row_end = cell.row_index + cell.row_span
            column_end = (
                cell.column_index + cell.column_span
            )

            if row_end > self.row_count:
                raise ValueError(
                    "Cell exceeds table row boundaries"
                )

            if column_end > self.column_count:
                raise ValueError(
                    "Cell exceeds table column boundaries"
                )

            for row in range(cell.row_index, row_end):
                for column in range(
                    cell.column_index,
                    column_end,
                ):
                    position = (row, column)

                    if position in occupied_positions:
                        raise ValueError(
                            f"Overlapping cells at {position}"
                        )

                    occupied_positions.add(position)

        return self


# ============================================================
# Figures and charts
# ============================================================


class ParsedFigure(BaseModel):
    figure_id: str

    sequence_index: int = Field(ge=0)

    caption: str | None = None
    description: str | None = None
    image_path: str | None = None

    section_path: list[str] = Field(
        default_factory=list
    )

    provenance: list[SourceProvenance] = Field(
        min_length=1
    )

    extraction_method: ExtractionMethod = (
        ExtractionMethod.DOCLING
    )


# ============================================================
# Parsing statistics
# ============================================================


class ParsingStatistics(BaseModel):
    page_count: int | None = Field(
        default=None,
        ge=0,
    )

    text_block_count: int = Field(default=0, ge=0)
    table_count: int = Field(default=0, ge=0)
    figure_count: int = Field(default=0, ge=0)

    tables_passed: int = Field(default=0, ge=0)
    tables_requiring_recovery: int = Field(default=0, ge=0)
    tables_recovered: int = Field(default=0, ge=0)
    tables_quarantined: int = Field(default=0, ge=0)
    tables_unvalidated: int = Field(default=0, ge=0)

    processing_time_seconds: float = Field(
        default=0,
        ge=0,
    )


# ============================================================
# Complete parsed document
# ============================================================


class ParsedDocument(BaseModel):
    schema_version: str = "1.0.0"

    document: FinancialDocument
    content_hash: str

    parser_name: str = "docling"
    parser_version: str

    status: ParsingStatus
    native_conversion_status: ParsingStatus | None = None

    text_blocks: list[TextBlock] = Field(
        default_factory=list
    )

    tables: list[ParsedTable] = Field(
        default_factory=list
    )

    figures: list[ParsedFigure] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    errors: list[str] = Field(
        default_factory=list
    )

    statistics: ParsingStatistics = Field(
        default_factory=ParsingStatistics
    )

    parsed_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_document_revision(self) -> ParsedDocument:

        if self.document.content_hash != self.content_hash:
            raise ValueError(
                "Parsed content hash does not match "
                "the registered document revision"
            )

        references = []

        for block in self.text_blocks:
            references.extend(block.provenance)

        for table in self.tables:
            references.extend(table.provenance)

            for cell in table.cells:
                references.extend(cell.provenance)

        for figure in self.figures:
            references.extend(figure.provenance)

        for reference in references:

            if reference.document_id != self.document.document_id:
                raise ValueError(
                    "Provenance document ID mismatch"
                )

            if reference.content_hash != self.content_hash:
                raise ValueError(
                    "Provenance content hash mismatch"
                )

        return self

    def refresh_statistics(self) -> None:

        self.statistics.text_block_count = len(
            self.text_blocks
        )

        self.statistics.table_count = len(
            self.tables
        )

        self.statistics.figure_count = len(
            self.figures
        )

        status_counts = {
            status: 0
            for status in TableQualityStatus
        }

        for table in self.tables:
            status_counts[table.quality.status] += 1

        self.statistics.tables_passed = status_counts[
            TableQualityStatus.PASSED
        ]

        self.statistics.tables_requiring_recovery = status_counts[
            TableQualityStatus.RECOVERY_REQUIRED
        ]

        self.statistics.tables_recovered = status_counts[
            TableQualityStatus.RECOVERED
        ]

        self.statistics.tables_quarantined = status_counts[
            TableQualityStatus.QUARANTINED
        ]

        self.statistics.tables_unvalidated = status_counts[
            TableQualityStatus.UNVALIDATED
        ]
