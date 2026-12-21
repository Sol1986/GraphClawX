
import pytest

from pydantic import ValidationError

from backend.parsing.models import (
    BoundingBox,
    CellShading,
    CoordinateOrigin,
    ExtractionMethod,
    ParsedTable,
    SourceProvenance,
    TableCell,
    TableQualityStatus,
)


def make_provenance():
    return SourceProvenance(
        document_id="test-document",
        content_hash="a" * 64,
        page_number=50,
    )


def test_pdf_provenance():

    provenance = make_provenance()

    assert provenance.page_number == 50


def test_html_provenance():

    provenance = SourceProvenance(
        document_id="test-sec-document",
        content_hash="b" * 64,
        section_title="Risk Factors",
        section_anchor="risk-factors",
    )

    assert provenance.page_number is None
    assert provenance.section_title == "Risk Factors"


def test_invalid_page_number():

    with pytest.raises(ValidationError):
        SourceProvenance(
            document_id="test",
            content_hash="a" * 64,
            page_number=0,
        )


def test_top_left_bounding_box():

    bbox = BoundingBox(
        left=10,
        top=20,
        right=100,
        bottom=200,
    )

    assert bbox.coordinate_origin == (
        CoordinateOrigin.TOP_LEFT
    )


def test_bottom_left_bounding_box():

    bbox = BoundingBox(
        left=10,
        top=200,
        right=100,
        bottom=20,
        coordinate_origin=CoordinateOrigin.BOTTOM_LEFT,
    )

    assert bbox.top == 200


def test_invalid_bounding_box():

    with pytest.raises(ValidationError):
        BoundingBox(
            left=100,
            top=20,
            right=10,
            bottom=200,
        )


def test_preserve_negative_value():

    cell = TableCell(
        row_index=0,
        column_index=0,
        raw_text="-436.0",
    )

    assert cell.raw_text == "-436.0"


def test_preserve_missing_value():

    cell = TableCell(
        row_index=0,
        column_index=0,
        raw_text="-",
    )

    assert cell.raw_text == "-"


def test_preserve_shading():

    cell = TableCell(
        row_index=0,
        column_index=0,
        raw_text="4,438.4",
        shading=CellShading.SHADED,
    )

    assert cell.shading == CellShading.SHADED


def test_merged_header():

    table = ParsedTable(
        table_id="table-1",
        sequence_index=0,
        row_count=2,
        column_count=4,
        provenance=[make_provenance()],
        cells=[
            TableCell(
                row_index=0,
                column_index=0,
                raw_text="2026",
                column_span=4,
                is_column_header=True,
            ),
            TableCell(
                row_index=1,
                column_index=0,
                raw_text="Q1",
            ),
        ],
    )

    assert table.cells[0].column_span == 4


def test_cell_outside_table():

    with pytest.raises(ValidationError):
        ParsedTable(
            table_id="invalid-table",
            sequence_index=0,
            row_count=2,
            column_count=2,
            provenance=[make_provenance()],
            cells=[
                TableCell(
                    row_index=5,
                    column_index=0,
                    raw_text="Invalid",
                )
            ],
        )


def test_overlapping_cells():

    with pytest.raises(ValidationError):
        ParsedTable(
            table_id="overlapping-table",
            sequence_index=0,
            row_count=2,
            column_count=2,
            provenance=[make_provenance()],
            cells=[
                TableCell(
                    row_index=0,
                    column_index=0,
                    column_span=2,
                    raw_text="2026",
                ),
                TableCell(
                    row_index=0,
                    column_index=1,
                    raw_text="Q1",
                ),
            ],
        )


def test_default_table_quality():

    table = ParsedTable(
        table_id="table-1",
        sequence_index=0,
        row_count=1,
        column_count=1,
        provenance=[make_provenance()],
    )

    assert table.quality.status == (
        TableQualityStatus.UNVALIDATED
    )


def test_vision_extraction_method():

    table = ParsedTable(
        table_id="recovered-table",
        sequence_index=0,
        row_count=1,
        column_count=1,
        provenance=[make_provenance()],
        extraction_method=ExtractionMethod.OPENCLAW_VISION,
    )

    assert table.extraction_method == (
        ExtractionMethod.OPENCLAW_VISION
    )


def test_json_serialization():

    table = ParsedTable(
        table_id="table-1",
        sequence_index=0,
        row_count=1,
        column_count=1,
        provenance=[make_provenance()],
        cells=[
            TableCell(
                row_index=0,
                column_index=0,
                raw_text="1,443",
            )
        ],
    )

    serialized = table.model_dump_json()

    restored = ParsedTable.model_validate_json(
        serialized
    )

    assert restored == table
