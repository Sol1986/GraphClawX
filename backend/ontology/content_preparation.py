
from __future__ import annotations

import hashlib

from collections import OrderedDict
from typing import Any

from backend.acquisition.registry import DocumentRegistry

from backend.parsing.models import (
    ParsedDocument,
    ParsedTable,
    ParsingStatus,
    TableQualityStatus,
)

from backend.parsing.storage import DocumentStorage


# ============================================================
# Configuration
# ============================================================


USABLE_TABLE_STATUSES = {
    TableQualityStatus.PASSED,
    TableQualityStatus.RECOVERED,
}

MAX_PAGE_SIZE = 50
MAX_TEXT_CHARACTERS = 16_000
MAX_TABLE_CHARACTERS = 20_000
MAX_TABLE_ROWS = 25


class ContentPreparationError(Exception):
    pass


# ============================================================
# Content preparation
# ============================================================


class OntologyContentPreparation:

    def __init__(
        self,
        registry: DocumentRegistry | None = None,
        storage: DocumentStorage | None = None,
    ):

        self.registry = (
            registry or DocumentRegistry()
        )

        self.storage = (
            storage or DocumentStorage()
        )

    # ========================================================
    # Shared helpers
    # ========================================================

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
        max_limit: int = MAX_PAGE_SIZE,
    ) -> None:

        if offset < 0:

            raise ValueError(
                "Offset cannot be negative"
            )

        if not 1 <= limit <= max_limit:

            raise ValueError(
                f"Limit must be between 1 and {max_limit}"
            )

    @staticmethod
    def _paginate(
        items: list,
        offset: int,
        limit: int,
    ) -> dict:

        selected = items[offset:offset + limit]

        next_offset = offset + len(selected)

        return {
            "total": len(items),
            "offset": offset,
            "returned": len(selected),
            "has_more": next_offset < len(items),
            "next_offset": (
                next_offset
                if next_offset < len(items)
                else None
            ),
            "items": selected,
        }

    @staticmethod
    def _section_id(
        section_path: list[str],
    ) -> str:

        import json

        value = json.dumps(
            section_path,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        return hashlib.sha256(
            value.encode("utf-8")
        ).hexdigest()[:24]

    @staticmethod
    def _provenance(
        references: list,
    ) -> list[dict]:

        return [
            reference.model_dump(
                mode="json",
                exclude_none=True,
            )
            for reference in references
        ]

    # ========================================================
    # Load processed documents
    # ========================================================

    def _load_document(
        self,
        document_id: str,
        content_hash: str | None = None,
    ) -> ParsedDocument:

        document = self.registry.get_document(
            document_id
        )

        if document is None:

            raise ContentPreparationError(
                "Document not found"
            )

        if not document.content_hash:

            raise ContentPreparationError(
                "Document has no downloaded revision"
            )

        if (
            content_hash is not None
            and document.content_hash != content_hash
        ):

            raise ContentPreparationError(
                "Document revision mismatch"
            )

        if not self.storage.exists(document):

            raise ContentPreparationError(
                "Document has no valid parsed content"
            )

        parsed = self.storage.load(document)

        if parsed.status == ParsingStatus.FAILED:

            raise ContentPreparationError(
                "Document parsing failed"
            )

        return parsed

    # ========================================================
    # Document discovery
    # ========================================================

    def list_documents(
        self,
        offset: int = 0,
        limit: int = 20,
    ) -> dict:

        self._validate_pagination(
            offset,
            limit,
        )

        items = []

        for document in self.registry.list_documents():

            if not document.content_hash:
                continue

            if not self.storage.exists(document):
                continue

            metadata = self.storage.get_metadata(
                document
            )

            if metadata.get("status") == (
                ParsingStatus.FAILED.value
            ):
                continue

            items.append({
                "document_id": document.document_id,
                "content_hash": document.content_hash,
                "title": document.title,
                "source": document.source.value,
                "document_type": (
                    document.document_type.value
                ),
                "publisher": document.publisher,
                "publication_date": (
                    document.publication_date.isoformat()
                ),
                "company_name": document.company_name,
                "ticker": document.ticker,
                "status": document.status.value,
                "statistics": metadata.get(
                    "statistics",
                    {},
                ),
            })

        return self._paginate(
            items,
            offset,
            limit,
        )

    # ========================================================
    # Section indexing
    # ========================================================

    def _build_section_index(
        self,
        parsed: ParsedDocument,
    ) -> dict[str, dict]:

        sections = OrderedDict()

        def ensure_section(
            section_path: list[str],
        ) -> dict:

            section_id = self._section_id(
                section_path
            )

            if section_id not in sections:

                sections[section_id] = {
                    "section_id": section_id,
                    "section_path": section_path,
                    "title": (
                        section_path[-1]
                        if section_path
                        else "Document introduction"
                    ),
                    "text_blocks": [],
                    "tables": [],
                    "pages": set(),
                }

            return sections[section_id]

        for block in sorted(
            parsed.text_blocks,
            key=lambda item: item.sequence_index,
        ):

            if not block.text.strip():
                continue

            section = ensure_section(
                block.section_path
            )

            section["text_blocks"].append(block)

            for reference in block.provenance:

                if reference.page_number is not None:

                    section["pages"].add(
                        reference.page_number
                    )

        for table in sorted(
            parsed.tables,
            key=lambda item: item.sequence_index,
        ):

            section = ensure_section(
                table.section_path
            )

            section["tables"].append(table)

            for reference in table.provenance:

                if reference.page_number is not None:

                    section["pages"].add(
                        reference.page_number
                    )

        return sections

    # ========================================================
    # Document inventory
    # ========================================================

    def get_document_inventory(
        self,
        document_id: str,
        content_hash: str | None = None,
    ) -> dict:

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        sections = self._build_section_index(
            parsed
        )

        parsed.refresh_statistics()

        document = parsed.document

        return {
            "document_id": document.document_id,
            "content_hash": parsed.content_hash,
            "title": document.title,
            "publisher": document.publisher,
            "source": document.source.value,
            "source_url": str(document.source_url),
            "document_type": (
                document.document_type.value
            ),
            "publication_date": (
                document.publication_date.isoformat()
            ),
            "company_name": document.company_name,
            "ticker": document.ticker,
            "cik": document.cik,
            "reporting_period_start": (
                document.reporting_period_start
                .isoformat()
                if document.reporting_period_start
                else None
            ),
            "reporting_period_end": (
                document.reporting_period_end
                .isoformat()
                if document.reporting_period_end
                else None
            ),
            "parsing_status": parsed.status.value,
            "section_count": len(sections),
            "statistics": (
                parsed.statistics.model_dump(
                    mode="json"
                )
            ),
            "usable_table_count": sum(
                table.quality.status
                in USABLE_TABLE_STATUSES
                for table in parsed.tables
            ),
            "unavailable_table_count": sum(
                table.quality.status
                not in USABLE_TABLE_STATUSES
                for table in parsed.tables
            ),
        }

    # ========================================================
    # List sections
    # ========================================================

    def list_sections(
        self,
        document_id: str,
        offset: int = 0,
        limit: int = 20,
        content_hash: str | None = None,
    ) -> dict:

        self._validate_pagination(
            offset,
            limit,
        )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        sections = self._build_section_index(
            parsed
        )

        items = []

        for section in sections.values():

            blocks = section["text_blocks"]

            tables = section["tables"]

            preview = (
                blocks[0].text[:300]
                if blocks
                else ""
            )

            items.append({
                "section_id": section["section_id"],
                "section_path": section["section_path"],
                "title": section["title"],
                "text_block_count": len(blocks),
                "table_count": len(tables),
                "usable_table_count": sum(
                    table.quality.status
                    in USABLE_TABLE_STATUSES
                    for table in tables
                ),
                "pages": sorted(section["pages"]),
                "preview": preview,
            })

        return {
            "document_id": document_id,
            "content_hash": parsed.content_hash,
            **self._paginate(
                items,
                offset,
                limit,
            ),
        }

    # ========================================================
    # Read section text
    # ========================================================

    def read_section(
        self,
        document_id: str,
        section_id: str,
        offset: int = 0,
        limit: int = 20,
        character_offset: int = 0,
        content_hash: str | None = None,
    ) -> dict:

        self._validate_pagination(
            offset,
            limit,
        )

        if character_offset < 0:

            raise ValueError(
                "Character offset cannot be negative"
            )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        sections = self._build_section_index(
            parsed
        )

        if section_id not in sections:

            raise ContentPreparationError(
                "Section not found"
            )

        section = sections[section_id]

        blocks = section["text_blocks"]

        items = []

        remaining = MAX_TEXT_CHARACTERS

        next_offset = offset

        next_character_offset = character_offset

        for index in range(
            offset,
            min(offset + limit, len(blocks)),
        ):

            block = blocks[index]

            start = (
                character_offset
                if index == offset
                else 0
            )

            if start >= len(block.text):

                raise ContentPreparationError(
                    "Character offset exceeds text block"
                )

            if remaining <= 0:
                break

            text = block.text[
                start:start + remaining
            ]

            end = start + len(text)

            items.append({
                "block_id": block.block_id,
                "block_type": block.block_type.value,
                "text": text,
                "character_start": start,
                "character_end": end,
                "truncated": end < len(block.text),
                "provenance": self._provenance(
                    block.provenance
                ),
            })

            remaining -= len(text)

            if end < len(block.text):

                next_offset = index

                next_character_offset = end

                break

            next_offset = index + 1

            next_character_offset = 0

        has_more = next_offset < len(blocks)

        return {
            "document_id": document_id,
            "content_hash": parsed.content_hash,
            "section_id": section_id,
            "section_path": section["section_path"],
            "total_blocks": len(blocks),
            "returned_blocks": len(items),
            "has_more": has_more,
            "next_offset": (
                next_offset if has_more else None
            ),
            "next_character_offset": (
                next_character_offset
                if has_more
                else None
            ),
            "items": items,
        }

    # ========================================================
    # Table discovery
    # ========================================================

    def list_tables(
        self,
        document_id: str,
        section_id: str | None = None,
        offset: int = 0,
        limit: int = 20,
        content_hash: str | None = None,
    ) -> dict:

        self._validate_pagination(
            offset,
            limit,
        )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        if section_id is not None:

            sections = self._build_section_index(
                parsed
            )

            if section_id not in sections:

                raise ContentPreparationError(
                    "Section not found"
                )

            tables = sections[section_id]["tables"]

        else:

            tables = parsed.tables

        items = []

        for table in tables:

            if table.quality.status not in (
                USABLE_TABLE_STATUSES
            ):
                continue

            header_preview = [
                cell.raw_text[:200]
                for cell in table.cells
                if cell.is_column_header
                and not cell.uncertain
                and cell.raw_text
            ][:12]

            items.append({
                "table_id": table.table_id,
                "title": table.title,
                "caption": (
                    table.caption[:500]
                    if table.caption
                    else None
                ),
                "section_path": table.section_path,
                "section_id": self._section_id(
                    table.section_path
                ),
                "row_count": table.row_count,
                "column_count": table.column_count,
                "quality_status": (
                    table.quality.status.value
                ),
                "extraction_method": (
                    table.extraction_method.value
                ),
                "uncertain_cell_count": sum(
                    cell.uncertain
                    for cell in table.cells
                ),
                "header_preview": header_preview,
                "pages": sorted({
                    reference.page_number
                    for reference in table.provenance
                    if reference.page_number
                    is not None
                }),
            })

        return {
            "document_id": document_id,
            "content_hash": parsed.content_hash,
            **self._paginate(
                items,
                offset,
                limit,
            ),
        }

    # ========================================================
    # Uncertainty filtering
    # ========================================================

    @staticmethod
    def _uncertainty_dependencies(
        table: ParsedTable,
    ) -> tuple[set[int], set[int]]:

        blocked_rows = set()

        blocked_columns = set()

        for cell in table.cells:

            if not cell.uncertain:
                continue

            if cell.is_row_header:

                blocked_rows.update(
                    range(
                        cell.row_index,
                        cell.row_index + cell.row_span,
                    )
                )

            if cell.is_column_header:

                blocked_columns.update(
                    range(
                        cell.column_index,
                        cell.column_index
                        + cell.column_span,
                    )
                )

        return blocked_rows, blocked_columns

    def _prepare_table_cells(
        self,
        table: ParsedTable,
    ) -> tuple[list[dict], dict]:

        blocked_rows, blocked_columns = (
            self._uncertainty_dependencies(table)
        )

        cells = []

        excluded_count = 0

        for cell in sorted(
            table.cells,
            key=lambda item: (
                item.row_index,
                item.column_index,
            ),
        ):

            covered_rows = set(
                range(
                    cell.row_index,
                    cell.row_index + cell.row_span,
                )
            )

            covered_columns = set(
                range(
                    cell.column_index,
                    cell.column_index + cell.column_span,
                )
            )

            reason = None

            if cell.uncertain:

                reason = "uncertain_cell"

            elif covered_rows & blocked_rows:

                reason = "uncertain_row_header"

            elif covered_columns & blocked_columns:

                reason = "uncertain_column_header"

            if reason is not None:

                excluded_count += 1

            cells.append({
                "row_index": cell.row_index,
                "column_index": cell.column_index,
                "row_span": cell.row_span,
                "column_span": cell.column_span,
                "raw_text": (
                    cell.raw_text
                    if reason is None
                    else None
                ),
                "is_column_header": (
                    cell.is_column_header
                ),
                "is_row_header": cell.is_row_header,
                "shading": cell.shading.value,
                "usable": reason is None,
                "exclusion_reason": reason,
            })

        return cells, {
            "blocked_rows": sorted(blocked_rows),
            "blocked_columns": sorted(
                blocked_columns
            ),
            "excluded_cell_count": excluded_count,
        }

    # ========================================================
    # Read table content
    # ========================================================

    def read_table(
        self,
        document_id: str,
        table_id: str,
        row_offset: int = 0,
        row_limit: int = 10,
        content_hash: str | None = None,
    ) -> dict:

        import json

        self._validate_pagination(
            row_offset,
            row_limit,
            MAX_TABLE_ROWS,
        )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        table = next(
            (
                item
                for item in parsed.tables
                if item.table_id == table_id
            ),
            None,
        )

        if table is None:

            raise ContentPreparationError(
                "Table not found"
            )

        if table.quality.status not in (
            USABLE_TABLE_STATUSES
        ):

            raise ContentPreparationError(
                "Table is not available for extraction"
            )

        cells, uncertainty = (
            self._prepare_table_cells(table)
        )

        headers = [
            cell
            for cell in cells
            if cell["is_column_header"]
        ]

        metadata = {
            "document_id": document_id,
            "content_hash": parsed.content_hash,
            "table_id": table.table_id,
            "title": table.title,
            "caption": table.caption,
            "section_path": table.section_path,
            "row_count": table.row_count,
            "column_count": table.column_count,
            "quality_status": (
                table.quality.status.value
            ),
            "extraction_method": (
                table.extraction_method.value
            ),
            "footnotes": table.footnotes,
            "provenance": self._provenance(
                table.provenance
            ),
            "uncertainty": uncertainty,
            "headers": headers,
        }

        base_size = len(
            json.dumps(
                metadata,
                ensure_ascii=False,
            )
        )

        remaining = (
            MAX_TABLE_CHARACTERS - base_size
        )

        if remaining <= 0:

            raise ContentPreparationError(
                "Table metadata exceeds output limit"
            )

        rows = []

        next_row_offset = row_offset

        for row_index in range(
            row_offset,
            min(
                row_offset + row_limit,
                table.row_count,
            ),
        ):

            row_cells = [
                cell
                for cell in cells
                if (
                    cell["row_index"]
                    <= row_index
                    < cell["row_index"]
                    + cell["row_span"]
                )
                and not cell["is_column_header"]
            ]

            row = {
                "row_index": row_index,
                "cells": row_cells,
            }

            row_size = len(
                json.dumps(
                    row,
                    ensure_ascii=False,
                )
            )

            if row_size > remaining:

                if not rows:

                    raise ContentPreparationError(
                        "Single table row exceeds "
                        "available output budget"
                    )

                break

            rows.append(row)

            remaining -= row_size

            next_row_offset = row_index + 1

        has_more = (
            next_row_offset < table.row_count
        )

        return {
            **metadata,
            "rows": rows,
            "row_offset": row_offset,
            "returned_rows": len(rows),
            "has_more": has_more,
            "next_row_offset": (
                next_row_offset
                if has_more
                else None
            ),
        }

    # ========================================================
    # Retrieve exact text evidence
    # ========================================================

    def get_text_block(
        self,
        document_id: str,
        block_id: str,
        character_offset: int = 0,
        content_hash: str | None = None,
    ) -> dict:

        if character_offset < 0:

            raise ValueError(
                "Character offset cannot be negative"
            )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        block = next(
            (
                item
                for item in parsed.text_blocks
                if item.block_id == block_id
            ),
            None,
        )

        if block is None:

            raise ContentPreparationError(
                "Text block not found"
            )

        if character_offset > len(block.text):

            raise ContentPreparationError(
                "Character offset exceeds text block"
            )

        text = block.text[
            character_offset:
            character_offset + MAX_TEXT_CHARACTERS
        ]

        end = character_offset + len(text)

        return {
            "document_id": document_id,
            "content_hash": parsed.content_hash,
            "block_id": block.block_id,
            "block_type": block.block_type.value,
            "section_path": block.section_path,
            "text": text,
            "character_start": character_offset,
            "character_end": end,
            "has_more": end < len(block.text),
            "next_character_offset": (
                end
                if end < len(block.text)
                else None
            ),
            "provenance": self._provenance(
                block.provenance
            ),
        }

    # ========================================================
    # Evidence retrieval for ontology validation
    # ========================================================

    def get_evidence(
        self,
        document_id: str,
        content_hash: str,
        block_id: str | None = None,
        table_id: str | None = None,
    ) -> dict[str, Any]:

        if bool(block_id) == bool(table_id):

            raise ValueError(
                "Provide exactly one block_id or table_id"
            )

        parsed = self._load_document(
            document_id,
            content_hash,
        )

        if block_id:

            block = next(
                (
                    item
                    for item in parsed.text_blocks
                    if item.block_id == block_id
                ),
                None,
            )

            if block is None:

                raise ContentPreparationError(
                    "Evidence text block not found"
                )

            return {
                "document_id": document_id,
                "content_hash": content_hash,
                "block_id": block_id,
                "text": block.text,
                "provenance": self._provenance(
                    block.provenance
                ),
            }

        table = next(
            (
                item
                for item in parsed.tables
                if item.table_id == table_id
            ),
            None,
        )

        if table is None:

            raise ContentPreparationError(
                "Evidence table not found"
            )

        if table.quality.status not in (
            USABLE_TABLE_STATUSES
        ):

            raise ContentPreparationError(
                "Evidence table is unavailable"
            )

        cells, uncertainty = (
            self._prepare_table_cells(table)
        )

        return {
            "document_id": document_id,
            "content_hash": content_hash,
            "table_id": table_id,
            "title": table.title,
            "caption": table.caption,
            "footnotes": table.footnotes,
            "cells": cells,
            "uncertainty": uncertainty,
            "provenance": self._provenance(
                table.provenance
            ),
        }
