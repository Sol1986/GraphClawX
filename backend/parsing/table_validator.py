
from __future__ import annotations

import re

from dataclasses import dataclass
from datetime import datetime, timezone

from backend.acquisition.models import DocumentFormat

from backend.parsing.models import (
    ExtractionMethod,
    ParsedDocument,
    ParsedTable,
    ParsingStatus,
    TableQualityAssessment,
    TableQualityIssue,
    TableQualityStatus,
)


# ============================================================
# Validation configuration
# ============================================================


@dataclass(frozen=True)
class TableValidationConfig:

    min_grid_coverage: float = 0.80

    max_empty_cell_ratio: float = 0.70

    max_suspicious_cell_ratio: float = 0.10

    min_cells_for_ratio_checks: int = 10

    max_grid_positions: int = 250_000


# Detect standalone numeric tokens.
#
# Examples:
#   1,443
#   -436.0
#   (125.5)
#   25%

NUMERIC_PATTERN = re.compile(
    r"(?<![\w.])"
    r"\(?[-+]?"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d+)?"
    r"%?\)?"
    r"(?![\w.])"
)


class TableValidator:

    def __init__(
        self,
        config: TableValidationConfig | None = None,
    ):

        self.config = config or TableValidationConfig()

    # ========================================================
    # Helper methods
    # ========================================================

    @staticmethod
    def _is_empty(value: str | None) -> bool:

        return value is None or not value.strip()

    @staticmethod
    def _has_multiple_numeric_values(
        value: str | None,
    ) -> bool:

        if not value:
            return False

        value = value.strip()

        # Require whitespace-separated numeric tokens.
        # This avoids flagging most ordinary labels.
        tokens = value.split()

        if len(tokens) < 2:
            return False

        return all(
            NUMERIC_PATTERN.fullmatch(token)
            is not None
            for token in tokens
        )

    @staticmethod
    def _issue(
        code: str,
        message: str,
        requires_recovery: bool = False,
        row_index: int | None = None,
        column_index: int | None = None,
    ) -> TableQualityIssue:

        return TableQualityIssue(
            code=code,
            message=message,
            requires_recovery=requires_recovery,
            row_index=row_index,
            column_index=column_index,
        )

    # ========================================================
    # Grid coverage
    # ========================================================

    @staticmethod
    def _calculate_grid_coverage(
        table: ParsedTable,
    ) -> float:

        total_positions = (
            table.row_count * table.column_count
        )

        if total_positions == 0:
            return 0.0

        # ParsedTable already validates cell boundaries
        # and prevents overlapping cell spans.
        occupied_positions = sum(
            cell.row_span * cell.column_span
            for cell in table.cells
        )

        return occupied_positions / total_positions

    # ========================================================
    # Validate an individual table
    # ========================================================

    def validate_table(
        self,
        table: ParsedTable,
        document_format: DocumentFormat,
    ) -> TableQualityAssessment:

        # Preserve quarantined tables until explicitly
        # submitted through the recovery workflow.
        if table.quality.status == (
            TableQualityStatus.QUARANTINED
        ):
            return table.quality

        # Preserve structural conversion errors.
        issues = [
            issue
            for issue in table.quality.issues
            if issue.code == "TABLE_CONVERSION_ERROR"
        ]

        # ----------------------------------------------------
        # 1. Check source provenance
        # ----------------------------------------------------

        if document_format == DocumentFormat.PDF:

            has_page_reference = any(
                reference.page_number is not None
                for reference in table.provenance
            )

            if not has_page_reference:

                issues.append(
                    self._issue(
                        code="MISSING_PAGE_PROVENANCE",
                        message=(
                            "PDF table has no source page "
                            "reference for recovery"
                        ),
                        requires_recovery=True,
                    )
                )

                return TableQualityAssessment(
                    status=TableQualityStatus.QUARANTINED,
                    issues=issues,
                    validated_at=datetime.now(timezone.utc),
                )

        # ----------------------------------------------------
        # 2. Check table dimensions
        # ----------------------------------------------------

        if (
            table.row_count == 0
            or table.column_count == 0
        ):

            issues.append(
                self._issue(
                    code="EMPTY_TABLE_DIMENSIONS",
                    message="Table has zero rows or columns",
                    requires_recovery=True,
                )
            )

        grid_positions = (
            table.row_count * table.column_count
        )

        if grid_positions > self.config.max_grid_positions:

            issues.append(
                self._issue(
                    code="EXCESSIVE_TABLE_DIMENSIONS",
                    message=(
                        f"Table contains {grid_positions} "
                        "grid positions"
                    ),
                    requires_recovery=True,
                )
            )

        # ----------------------------------------------------
        # 3. Check missing cells
        # ----------------------------------------------------

        if not table.cells:

            issues.append(
                self._issue(
                    code="NO_TABLE_CELLS",
                    message="No cells were extracted",
                    requires_recovery=True,
                )
            )

        # ----------------------------------------------------
        # 4. Detect collapsed tables
        # ----------------------------------------------------

        if (
            table.row_count == 1
            and table.column_count == 1
        ):

            raw_text = (
                table.cells[0].raw_text
                if table.cells
                else None
            )

            requires_recovery = (
                self._is_empty(raw_text)
                or self._has_multiple_numeric_values(
                    raw_text
                )
            )

            issues.append(
                self._issue(
                    code="SINGLE_CELL_TABLE",
                    message=(
                        "Table contains only one grid cell"
                    ),
                    requires_recovery=requires_recovery,
                )
            )

        # ----------------------------------------------------
        # 5. Check empty content
        # ----------------------------------------------------

        non_empty_cells = [
            cell
            for cell in table.cells
            if not self._is_empty(cell.raw_text)
        ]

        if table.cells and not non_empty_cells:

            issues.append(
                self._issue(
                    code="EMPTY_TABLE_CONTENT",
                    message="All extracted cells are empty",
                    requires_recovery=True,
                )
            )

        # ----------------------------------------------------
        # 6. Check grid coverage
        # ----------------------------------------------------

        if grid_positions > 0:

            coverage = self._calculate_grid_coverage(
                table
            )

            if coverage < self.config.min_grid_coverage:

                issues.append(
                    self._issue(
                        code="LOW_GRID_COVERAGE",
                        message=(
                            f"Grid coverage is {coverage:.1%}; "
                            f"expected at least "
                            f"{self.config.min_grid_coverage:.1%}"
                        ),
                        requires_recovery=True,
                    )
                )

        # ----------------------------------------------------
        # 7. Check excessive empty cells
        # ----------------------------------------------------

        if len(table.cells) >= (
            self.config.min_cells_for_ratio_checks
        ):

            empty_count = (
                len(table.cells) - len(non_empty_cells)
            )

            empty_ratio = (
                empty_count / len(table.cells)
            )

            if empty_ratio > (
                self.config.max_empty_cell_ratio
            ):

                issues.append(
                    self._issue(
                        code="HIGH_EMPTY_CELL_RATIO",
                        message=(
                            f"{empty_ratio:.1%} of extracted "
                            "cells are empty"
                        ),
                        requires_recovery=False,
                    )
                )

        # ----------------------------------------------------
        # 8. Check uncertain cells
        # ----------------------------------------------------

        uncertain_cells = [
            cell
            for cell in table.cells
            if cell.uncertain
        ]

        if uncertain_cells:

            is_vision_recovery = (
                table.extraction_method
                == ExtractionMethod.OPENCLAW_VISION
            )

            issues.append(
                self._issue(
                    code="UNCERTAIN_CELLS",
                    message=(
                        f"{len(uncertain_cells)} cells "
                        "contain uncertain extraction results. "
                        "Exclude facts that depend on these cells "
                        "from knowledge graph ingestion."
                    ),
                    requires_recovery=not is_vision_recovery,
                )
            )

        # ----------------------------------------------------
        # 9. Detect potentially merged numeric values
        # ----------------------------------------------------

        data_cells = [
            cell
            for cell in non_empty_cells
            if not cell.is_column_header
            and not cell.is_row_header
        ]

        suspicious_cells = [
            cell
            for cell in data_cells
            if self._has_multiple_numeric_values(
                cell.raw_text
            )
        ]

        if suspicious_cells:

            suspicious_ratio = (
                len(suspicious_cells)
                / len(data_cells)
            )

            if suspicious_ratio >= (
                self.config.max_suspicious_cell_ratio
            ):

                issues.append(
                    self._issue(
                        code="POSSIBLE_MERGED_NUMERIC_VALUES",
                        message=(
                            f"{len(suspicious_cells)} data cells "
                            "contain multiple numeric tokens"
                        ),
                        requires_recovery=False,
                    )
                )

        # ----------------------------------------------------
        # 10. Determine final quality status
        # ----------------------------------------------------

        requires_recovery = any(
            issue.requires_recovery
            for issue in issues
        )

        if requires_recovery:

            status = TableQualityStatus.RECOVERY_REQUIRED

        elif table.extraction_method == (
            ExtractionMethod.OPENCLAW_VISION
        ):

            status = TableQualityStatus.RECOVERED

        else:

            status = TableQualityStatus.PASSED

        return TableQualityAssessment(
            status=status,
            issues=issues,
            validated_at=datetime.now(timezone.utc),
        )

    # ========================================================
    # Validate all tables in a document
    # ========================================================

    def validate_document(
        self,
        document: ParsedDocument,
    ) -> ParsedDocument:

        # Work on a copy so the original parsing output
        # remains available for inspection.
        validated = document.model_copy(deep=True)

        for table in validated.tables:

            table.quality = self.validate_table(
                table=table,
                document_format=(
                    validated.document.document_format
                ),
            )

        validated.refresh_statistics()

        has_unresolved_tables = (
            validated.statistics.tables_requiring_recovery > 0
            or validated.statistics.tables_quarantined > 0
            or validated.statistics.tables_unvalidated > 0
        )

        if validated.status == ParsingStatus.FAILED:

            pass

        elif has_unresolved_tables:

            validated.status = ParsingStatus.PARTIAL

        elif (
            document.status == ParsingStatus.SUCCESS
            and not validated.errors
        ):

            validated.status = ParsingStatus.SUCCESS

        else:

            # Conservatively preserve PARTIAL until we can
            # distinguish native parser failures from
            # pending table validation.
            validated.status = ParsingStatus.PARTIAL

        return ParsedDocument.model_validate(
            validated.model_dump()
        )
