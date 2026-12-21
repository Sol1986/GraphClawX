
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

from pathlib import Path

from backend.acquisition.models import FinancialDocument

from backend.parsing.models import (
    ParsedDocument,
    ParsedTable,
    SourceProvenance,
    TableQualityStatus,
    TextBlockType,
    utc_now,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_OUTPUT_ROOT = (
    PROJECT_ROOT / "data" / "processed"
)

MAX_MARKDOWN_GRID_POSITIONS = 250_000


class DocumentStorageError(Exception):
    """Raised when parsed document storage fails."""


class DocumentStorage:
    """
    Revision-specific storage for parsed financial documents.

    JSON is the authoritative representation.
    Markdown is a derived, human-readable representation.
    Metadata records processing status and file integrity.
    """

    def __init__(
        self,
        output_root: Path = DEFAULT_OUTPUT_ROOT,
    ) -> None:

        self.output_root = Path(output_root).resolve()

        self.output_root.mkdir(
            parents=True,
            exist_ok=True,
        )

    # ========================================================
    # Directory resolution
    # ========================================================

    @staticmethod
    def _safe_component(value: str) -> str:

        if not re.fullmatch(r"[a-zA-Z0-9._-]+", value):
            raise DocumentStorageError(
                f"Invalid path component: {value}"
            )

        if value in {".", ".."}:
            raise DocumentStorageError(
                "Invalid directory component"
            )

        return value

    def get_document_directory(
        self,
        document: FinancialDocument,
    ) -> Path:

        if not document.content_hash:
            raise DocumentStorageError(
                "Document has no content hash"
            )

        if not re.fullmatch(
            r"[a-f0-9]{64}",
            document.content_hash,
        ):
            raise DocumentStorageError(
                "Invalid SHA-256 content hash"
            )

        source = self._safe_component(
            document.source.value
        )

        source_identifier = self._safe_component(
            document.source_identifier
        )

        directory = (
            self.output_root
            / source
            / source_identifier
            / document.content_hash
        ).resolve()

        if not directory.is_relative_to(
            self.output_root
        ):
            raise DocumentStorageError(
                "Document directory escapes storage root"
            )

        return directory

    # ========================================================
    # Atomic file operations
    # ========================================================

    @staticmethod
    def _atomic_write(
        destination: Path,
        content: str,
    ) -> None:

        temporary_path = None

        try:

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                temporary_file.write(content)
                temporary_file.flush()

                os.fsync(
                    temporary_file.fileno()
                )

            os.replace(
                temporary_path,
                destination,
            )

        finally:

            if temporary_path is not None:
                temporary_path.unlink(
                    missing_ok=True
                )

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
    # Provenance formatting
    # ========================================================

    @staticmethod
    def _format_provenance(
        references: list[SourceProvenance],
    ) -> str:

        pages = sorted({
            reference.page_number
            for reference in references
            if reference.page_number is not None
        })

        sections = list(dict.fromkeys(
            reference.section_title
            for reference in references
            if reference.section_title
        ))

        anchors = list(dict.fromkeys(
            reference.section_anchor
            for reference in references
            if reference.section_anchor
        ))

        parts = []

        if pages:
            parts.append(
                "Pages: "
                + ", ".join(map(str, pages))
            )

        if sections:
            parts.append(
                "Sections: "
                + "; ".join(sections)
            )

        if anchors:
            parts.append(
                "Anchors: "
                + "; ".join(anchors)
            )

        if not parts:
            return "Source location unavailable"

        return " | ".join(parts)

    # ========================================================
    # Markdown table generation
    # ========================================================

    @staticmethod
    def _escape_cell(
        value: str | None,
    ) -> str:

        if value is None:
            return ""

        return (
            value
            .replace("\\", "\\\\")
            .replace("|", "\\|")
            .replace("\r\n", " ")
            .replace("\n", " ")
            .replace("\r", " ")
        )

    def _table_to_markdown(
        self,
        table: ParsedTable,
    ) -> str:

        lines = [
            f"### {table.title or table.table_identifier or table.table_id}",
            "",
            f"Table ID: `{table.table_id}`",
            f"Extraction method: {table.extraction_method.value}",
            f"Quality status: {table.quality.status.value}",
            self._format_provenance(table.provenance),
            "",
        ]

        if table.caption:
            lines.extend([
                table.caption,
                "",
            ])

        # Prevent defective tables from being presented
        # as usable financial evidence.

        usable_statuses = {
            TableQualityStatus.PASSED,
            TableQualityStatus.RECOVERED,
        }

        if table.quality.status not in usable_statuses:

            lines.append(
                "> Table excluded from Markdown data "
                "because validation or recovery is incomplete."
            )

            for issue in table.quality.issues:
                lines.append(
                    f"> {issue.code}: {issue.message}"
                )

            return "\n".join(lines)

        if (
            table.row_count == 0
            or table.column_count == 0
        ):
            lines.append("> Empty table")
            return "\n".join(lines)

        if (
            table.row_count * table.column_count
            > MAX_MARKDOWN_GRID_POSITIONS
        ):
            lines.append(
                "> Table exceeds Markdown rendering limit. "
                "Consult structured JSON."
            )
            return "\n".join(lines)

        grid = [
            [""] * table.column_count
            for _ in range(table.row_count)
        ]

        for cell in table.cells:

            if cell.uncertain:
                value = "[UNCERTAIN - DO NOT USE]"
            else:
                value = self._escape_cell(
                    cell.raw_text
                )

            # Repeat merged column headers across their
            # covered columns to preserve readable context.

            if cell.is_column_header:

                for row in range(
                    cell.row_index,
                    cell.row_index + cell.row_span,
                ):

                    for column in range(
                        cell.column_index,
                        cell.column_index + cell.column_span,
                    ):

                        grid[row][column] = value

            else:

                grid[cell.row_index][
                    cell.column_index
                ] = value

        # Use neutral column labels so that the original
        # first row is never incorrectly treated as a header.

        headers = [
            f"Column {index + 1}"
            for index in range(table.column_count)
        ]

        lines.append(
            "| " + " | ".join(headers) + " |"
        )

        lines.append(
            "| "
            + " | ".join(
                ["---"] * table.column_count
            )
            + " |"
        )

        for row in grid:

            lines.append(
                "| " + " | ".join(row) + " |"
            )

        if table.footnotes:

            lines.extend([
                "",
                "**Footnotes**",
                "",
            ])

            for footnote in table.footnotes:
                lines.append(f"- {footnote}")

        return "\n".join(lines)

    # ========================================================
    # Complete Markdown generation
    # ========================================================

    def generate_markdown(
        self,
        parsed: ParsedDocument,
    ) -> str:

        document = parsed.document

        lines = [
            f"# {document.title}",
            "",
            f"Document ID: `{document.document_id}`",
            f"Source: {document.source.value}",
            f"Publisher: {document.publisher}",
            f"Publication date: {document.publication_date}",
            f"Source URL: {document.source_url}",
            f"Content hash: `{parsed.content_hash}`",
            f"Parsing status: {parsed.status.value}",
            f"Parser: {parsed.parser_name} {parsed.parser_version}",
            "",
            "---",
            "",
        ]

        # Preserve original reading order across text,
        # tables and figures.

        items = []

        for block in parsed.text_blocks:
            items.append(
                (block.sequence_index, "text", block)
            )

        for table in parsed.tables:
            items.append(
                (table.sequence_index, "table", table)
            )

        for figure in parsed.figures:
            items.append(
                (figure.sequence_index, "figure", figure)
            )

        items.sort(
            key=lambda item: item[0]
        )

        for _, item_type, item in items:

            if item_type == "text":

                lines.append(
                    f"> Block: `{item.block_id}` | "
                    + self._format_provenance(
                        item.provenance
                    )
                )

                lines.append("")

                if item.block_type in {
                    TextBlockType.TITLE,
                    TextBlockType.HEADING,
                }:

                    level = min(
                        (item.heading_level or 1) + 1,
                        6,
                    )

                    lines.append(
                        f"{'#' * level} {item.text}"
                    )

                elif (
                    item.block_type
                    == TextBlockType.LIST_ITEM
                ):

                    lines.append(
                        f"- {item.text}"
                    )

                else:

                    lines.append(item.text)

            elif item_type == "table":

                lines.append(
                    self._table_to_markdown(item)
                )

            elif item_type == "figure":

                lines.append(
                    f"### Figure: {item.figure_id}"
                )

                lines.append(
                    self._format_provenance(
                        item.provenance
                    )
                )

                if item.caption:
                    lines.append(item.caption)

                if item.description:
                    lines.append(item.description)

                if item.image_path:
                    lines.append(
                        f"Image path: `{item.image_path}`"
                    )

            lines.extend(["", ""])

        return "\n".join(lines)

    # ========================================================
    # Save parsed document
    # ========================================================

    def save(
        self,
        parsed: ParsedDocument,
    ) -> Path:

        # Revalidate the complete document, including
        # any changes made during table recovery.

        parsed = ParsedDocument.model_validate(
            parsed.model_dump()
        )

        parsed.refresh_statistics()

        directory = self.get_document_directory(
            parsed.document
        )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        json_path = directory / "document.json"
        markdown_path = directory / "document.md"
        metadata_path = directory / "metadata.json"

        try:

            json_content = parsed.model_dump_json(
                indent=2
            )

            markdown_content = self.generate_markdown(
                parsed
            )

            self._atomic_write(
                json_path,
                json_content,
            )

            self._atomic_write(
                markdown_path,
                markdown_content,
            )

            metadata = {
                "schema_version": parsed.schema_version,
                "document_id": parsed.document.document_id,
                "source": parsed.document.source.value,
                "source_identifier": (
                    parsed.document.source_identifier
                ),
                "title": parsed.document.title,
                "content_hash": parsed.content_hash,
                "source_url": str(
                    parsed.document.source_url
                ),
                "publication_date": (
                    parsed.document.publication_date.isoformat()
                ),
                "parser_name": parsed.parser_name,
                "parser_version": parsed.parser_version,
                "parsing_status": parsed.status.value,
                "parsed_at": parsed.parsed_at.isoformat(),
                "saved_at": utc_now().isoformat(),
                "statistics": (
                    parsed.statistics.model_dump(
                        mode="json"
                    )
                ),
                "warning_count": len(parsed.warnings),
                "error_count": len(parsed.errors),
                "files": {
                    "document.json": {
                        "sha256": self._hash_file(
                            json_path
                        ),
                        "size_bytes": (
                            json_path.stat().st_size
                        ),
                    },
                    "document.md": {
                        "sha256": self._hash_file(
                            markdown_path
                        ),
                        "size_bytes": (
                            markdown_path.stat().st_size
                        ),
                    },
                },
            }

            # Write metadata last as the completion marker.

            self._atomic_write(
                metadata_path,
                json.dumps(
                    metadata,
                    indent=2,
                    ensure_ascii=False,
                ),
            )

            return directory

        except Exception as error:

            raise DocumentStorageError(
                f"Unable to save parsed document: {error}"
            ) from error

    # ========================================================
    # Retrieve metadata
    # ========================================================

    def get_metadata(
        self,
        document: FinancialDocument,
    ) -> dict:

        directory = self.get_document_directory(
            document
        )

        metadata_path = directory / "metadata.json"

        try:

            metadata = json.loads(
                metadata_path.read_text(
                    encoding="utf-8"
                )
            )

            if (
                metadata["document_id"]
                != document.document_id
            ):
                raise DocumentStorageError(
                    "Stored document ID mismatch"
                )

            if (
                metadata["content_hash"]
                != document.content_hash
            ):
                raise DocumentStorageError(
                    "Stored revision hash mismatch"
                )

            return metadata

        except Exception as error:

            raise DocumentStorageError(
                f"Unable to read metadata: {error}"
            ) from error

    # ========================================================
    # Storage integrity verification
    # ========================================================

    def _verify_files(
        self,
        directory: Path,
        metadata: dict,
    ) -> None:

        for filename in (
            "document.json",
            "document.md",
        ):

            path = directory / filename

            if not path.is_file():
                raise DocumentStorageError(
                    f"Missing stored file: {filename}"
                )

            expected = metadata["files"][filename]

            if (
                path.stat().st_size
                != expected["size_bytes"]
            ):
                raise DocumentStorageError(
                    f"File size mismatch: {filename}"
                )

            if (
                self._hash_file(path)
                != expected["sha256"]
            ):
                raise DocumentStorageError(
                    f"File integrity mismatch: {filename}"
                )

    # ========================================================
    # Check whether a complete revision exists
    # ========================================================

    def exists(
        self,
        document: FinancialDocument,
    ) -> bool:

        try:

            directory = self.get_document_directory(
                document
            )

            metadata = self.get_metadata(
                document
            )

            self._verify_files(
                directory,
                metadata,
            )

            return True

        except (
            DocumentStorageError,
            OSError,
            KeyError,
            TypeError,
        ):

            return False

    # ========================================================
    # Load parsed document
    # ========================================================

    def load(
        self,
        document: FinancialDocument,
    ) -> ParsedDocument:

        directory = self.get_document_directory(
            document
        )

        try:

            metadata = self.get_metadata(
                document
            )

            self._verify_files(
                directory,
                metadata,
            )

            json_path = directory / "document.json"

            parsed = ParsedDocument.model_validate_json(
                json_path.read_text(
                    encoding="utf-8"
                )
            )

            if (
                parsed.document.document_id
                != document.document_id
            ):
                raise DocumentStorageError(
                    "Loaded document ID mismatch"
                )

            if (
                parsed.content_hash
                != document.content_hash
            ):
                raise DocumentStorageError(
                    "Loaded revision hash mismatch"
                )

            parsed.refresh_statistics()

            return parsed

        except Exception as error:

            raise DocumentStorageError(
                f"Unable to load parsed document: {error}"
            ) from error
