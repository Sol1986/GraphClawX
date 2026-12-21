
from __future__ import annotations

import hashlib
import logging
import time

from importlib.metadata import version
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.accelerator_options import (
    AcceleratorDevice,
    AcceleratorOptions,
)
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    TableFormerMode,
)
from docling.document_converter import (
    DocumentConverter,
    PdfFormatOption,
)

from docling_core.types.doc import (
    TextItem,
    TableItem,
    PictureItem,
)

from backend.acquisition.models import (
    FinancialDocument,
    DocumentFormat,
)

from backend.parsing.models import (
    BoundingBox,
    CoordinateOrigin,
    ExtractionMethod,
    ParsedDocument,
    ParsedFigure,
    ParsedTable,
    ParsingStatus,
    SourceProvenance,
    TableCell,
    TableQualityAssessment,
    TableQualityIssue,
    TableQualityStatus,
    TextBlock,
    TextBlockType,
)


logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class DocumentParsingError(Exception):
    pass


class DocumentParser:

    def __init__(
        self,
        use_gpu: bool = True,
        num_threads: int = 8,
    ):

        self.use_gpu = use_gpu
        self.num_threads = num_threads

        self.parser_version = version("docling")

        # Reuse the converter across documents.
        self.converter = self._create_converter()

    # ========================================================
    # Docling configuration
    # ========================================================

    def _create_converter(self) -> DocumentConverter:

        device = (
            AcceleratorDevice.CUDA
            if self.use_gpu
            else AcceleratorDevice.CPU
        )

        options = PdfPipelineOptions()

        options.accelerator_options = AcceleratorOptions(
            num_threads=self.num_threads,
            device=device,
        )

        # Our initial EIA documents are digitally generated PDFs.
        options.do_ocr = False

        options.do_table_structure = True

        options.table_structure_options.mode = (
            TableFormerMode.ACCURATE
        )

        options.table_structure_options.do_cell_matching = True

        # Generate images only when recovery is required.
        options.generate_page_images = False
        options.generate_picture_images = False

        return DocumentConverter(
            allowed_formats=[
                InputFormat.PDF,
                InputFormat.HTML,
                InputFormat.XML_XBRL,
            ],
            format_options={
                InputFormat.PDF: PdfFormatOption(
                    pipeline_options=options
                )
            },
        )

    # ========================================================
    # Source document validation
    # ========================================================

    @staticmethod
    def _resolve_document_path(
        document: FinancialDocument,
    ) -> Path:

        if not document.local_path:
            raise DocumentParsingError(
                "Document has no registered local path"
            )

        path = Path(document.local_path)

        if not path.is_absolute():
            path = PROJECT_ROOT / path

        path = path.resolve()

        document_root = (
            PROJECT_ROOT / "data" / "documents"
        ).resolve()

        if not path.is_relative_to(document_root):
            raise DocumentParsingError(
                "Document path is outside the document directory"
            )

        if not path.is_file():
            raise DocumentParsingError(
                f"Document file not found: {path}"
            )

        return path

    @staticmethod
    def _verify_content_hash(
        path: Path,
        expected_hash: str,
    ) -> None:

        with path.open("rb") as file:
            actual_hash = hashlib.file_digest(
                file,
                "sha256",
            ).hexdigest()

        if actual_hash != expected_hash:
            raise DocumentParsingError(
                "Document content does not match "
                "the registered revision"
            )

    # ========================================================
    # Source provenance
    # ========================================================

    @staticmethod
    def _convert_bbox(bbox) -> BoundingBox | None:

        if bbox is None:
            return None

        origin = getattr(
            bbox.coord_origin,
            "value",
            str(bbox.coord_origin),
        )

        normalized_origin = str(origin).upper()

        coordinate_origin = (
            CoordinateOrigin.BOTTOM_LEFT
            if normalized_origin == "BOTTOMLEFT"
            else CoordinateOrigin.TOP_LEFT
        )

        return BoundingBox(
            left=float(bbox.l),
            top=float(bbox.t),
            right=float(bbox.r),
            bottom=float(bbox.b),
            coordinate_origin=coordinate_origin,
        )

    def _get_provenance(
        self,
        item,
        document: FinancialDocument,
        section_path: list[str],
    ) -> list[SourceProvenance]:

        references = []

        source_reference = str(
            getattr(item, "self_ref", "")
        ) or None

        section_title = (
            section_path[-1]
            if section_path
            else None
        )

        for prov in getattr(item, "prov", []):

            page_number = (
                prov.page_no
                if document.document_format == DocumentFormat.PDF
                else None
            )

            references.append(
                SourceProvenance(
                    document_id=document.document_id,
                    content_hash=document.content_hash,
                    page_number=page_number,
                    section_title=section_title,
                    source_reference=source_reference,
                    bounding_box=self._convert_bbox(
                        getattr(prov, "bbox", None)
                    ),
                )
            )

        # HTML elements may not contain page provenance.
        if not references:

            references.append(
                SourceProvenance(
                    document_id=document.document_id,
                    content_hash=document.content_hash,
                    section_title=section_title,
                    source_reference=source_reference,
                )
            )

        return references

    # ========================================================
    # Text conversion
    # ========================================================

    @staticmethod
    def _get_text_type(item) -> TextBlockType:

        label = getattr(
            item.label,
            "value",
            str(item.label),
        )

        mapping = {
            "title": TextBlockType.TITLE,
            "section_header": TextBlockType.HEADING,
            "paragraph": TextBlockType.PARAGRAPH,
            "text": TextBlockType.PARAGRAPH,
            "list_item": TextBlockType.LIST_ITEM,
            "caption": TextBlockType.CAPTION,
            "footnote": TextBlockType.FOOTNOTE,
        }

        return mapping.get(
            label,
            TextBlockType.OTHER,
        )

    def _convert_text(
        self,
        item,
        document: FinancialDocument,
        sequence_index: int,
        section_path: list[str],
    ) -> TextBlock:

        block_type = self._get_text_type(item)

        heading_level = None

        if block_type == TextBlockType.HEADING:
            heading_level = getattr(item, "level", 1)

        return TextBlock(
            block_id=f"text-{sequence_index:06d}",
            block_type=block_type,
            text=item.text,
            sequence_index=sequence_index,
            heading_level=heading_level,
            section_path=section_path.copy(),
            provenance=self._get_provenance(
                item,
                document,
                section_path,
            ),
        )

    # ========================================================
    # Table conversion
    # ========================================================

    @staticmethod
    def _get_caption(item, docling_document) -> str | None:

        captions = []

        for reference in getattr(item, "captions", []):

            caption_item = reference.resolve(
                docling_document
            )

            text = getattr(caption_item, "text", "")

            if text.strip():
                captions.append(text)

        return "\n".join(captions) or None

    @staticmethod
    def _get_footnotes(item, docling_document) -> list[str]:

        footnotes = []

        for reference in getattr(item, "footnotes", []):

            footnote_item = reference.resolve(
                docling_document
            )

            text = getattr(footnote_item, "text", "")

            if text.strip():
                footnotes.append(text)

        return footnotes

    def _convert_table(
        self,
        item,
        document: FinancialDocument,
        docling_document,
        sequence_index: int,
        section_path: list[str],
    ) -> ParsedTable:

        table_id = f"table-{sequence_index:06d}"

        provenance = self._get_provenance(
            item,
            document,
            section_path,
        )

        caption = self._get_caption(
            item,
            docling_document,
        )

        footnotes = self._get_footnotes(
            item,
            docling_document,
        )

        cells = []

        try:

            for source_cell in item.data.table_cells:

                cell_provenance = []

                source_bbox = getattr(
                    source_cell,
                    "bbox",
                    None,
                )

                # Only associate cell coordinates with a page
                # when the table has one unambiguous PDF page.
                if (
                    source_bbox is not None
                    and len(provenance) == 1
                    and provenance[0].page_number is not None
                ):

                    cell_provenance.append(
                        SourceProvenance(
                            document_id=document.document_id,
                            content_hash=document.content_hash,
                            page_number=provenance[0].page_number,
                            section_title=provenance[0].section_title,
                            source_reference=provenance[0].source_reference,
                            bounding_box=self._convert_bbox(
                                source_bbox
                            ),
                        )
                    )

                cells.append(
                    TableCell(
                        row_index=source_cell.start_row_offset_idx,
                        column_index=source_cell.start_col_offset_idx,
                        raw_text=source_cell.text,
                        row_span=source_cell.row_span,
                        column_span=source_cell.col_span,
                        is_column_header=source_cell.column_header,
                        is_row_header=source_cell.row_header,
                        provenance=cell_provenance,
                    )
                )

            return ParsedTable(
                table_id=table_id,
                caption=caption,
                sequence_index=sequence_index,
                row_count=item.data.num_rows,
                column_count=item.data.num_cols,
                cells=cells,
                footnotes=footnotes,
                section_path=section_path.copy(),
                provenance=provenance,
                extraction_method=ExtractionMethod.DOCLING,
            )

        except (ValueError, TypeError, AttributeError) as exc:

            # Retain the table identity and source location.
            # A malformed table must not stop document parsing.

            logger.warning(
                "Table conversion failed for %s: %s",
                table_id,
                exc,
            )

            return ParsedTable(
                table_id=table_id,
                caption=caption,
                sequence_index=sequence_index,
                row_count=max(0, item.data.num_rows),
                column_count=max(0, item.data.num_cols),
                footnotes=footnotes,
                section_path=section_path.copy(),
                provenance=provenance,
                extraction_method=ExtractionMethod.DOCLING,
                quality=TableQualityAssessment(
                    status=TableQualityStatus.RECOVERY_REQUIRED,
                    issues=[
                        TableQualityIssue(
                            code="TABLE_CONVERSION_ERROR",
                            message=str(exc),
                            requires_recovery=True,
                        )
                    ],
                ),
            )

    # ========================================================
    # Figure conversion
    # ========================================================

    def _convert_figure(
        self,
        item,
        document: FinancialDocument,
        docling_document,
        sequence_index: int,
        section_path: list[str],
    ) -> ParsedFigure:

        return ParsedFigure(
            figure_id=f"figure-{sequence_index:06d}",
            sequence_index=sequence_index,
            caption=self._get_caption(
                item,
                docling_document,
            ),
            section_path=section_path.copy(),
            provenance=self._get_provenance(
                item,
                document,
                section_path,
            ),
        )

    # ========================================================
    # Main parsing workflow
    # ========================================================

    def parse(
        self,
        document: FinancialDocument,
    ) -> ParsedDocument:

        started = time.perf_counter()

        if not document.content_hash:
            raise DocumentParsingError(
                "Document has no registered content hash"
            )

        source_path = self._resolve_document_path(
            document
        )

        self._verify_content_hash(
            source_path,
            document.content_hash,
        )

        logger.info(
            "Parsing document: %s",
            document.title,
        )

        try:

            result = self.converter.convert(
                source_path,
                raises_on_error=False,
            )

        except Exception as exc:

            raise DocumentParsingError(
                f"Docling conversion failed: {exc}"
            ) from exc

        conversion_status = getattr(
            result.status,
            "value",
            str(result.status),
        )

        if conversion_status not in {
            "success",
            "partial_success",
        }:

            raise DocumentParsingError(
                f"Docling returned status: {conversion_status}"
            )

        docling_document = result.document

        native_status = (
            ParsingStatus.SUCCESS
            if conversion_status == "success"
            else ParsingStatus.PARTIAL
        )

        parsed = ParsedDocument(
            document=document,
            content_hash=document.content_hash,
            parser_version=self.parser_version,
            status=native_status,
            native_conversion_status=native_status,
        )

        section_stack: list[tuple[int, str]] = []

        for sequence_index, (item, _) in enumerate(
            docling_document.iterate_items()
        ):

            if isinstance(item, TextItem):

                block_type = self._get_text_type(item)

                if block_type == TextBlockType.HEADING:

                    level = getattr(item, "level", 1)

                    while (
                        section_stack
                        and section_stack[-1][0] >= level
                    ):
                        section_stack.pop()

                    section_stack.append(
                        (level, item.text)
                    )

                elif block_type == TextBlockType.TITLE:

                    section_stack.clear()

                section_path = [
                    title
                    for _, title in section_stack
                ]

                if item.text.strip():

                    parsed.text_blocks.append(
                        self._convert_text(
                            item,
                            document,
                            sequence_index,
                            section_path,
                        )
                    )

            elif isinstance(item, TableItem):

                section_path = [
                    title
                    for _, title in section_stack
                ]

                parsed.tables.append(
                    self._convert_table(
                        item,
                        document,
                        docling_document,
                        sequence_index,
                        section_path,
                    )
                )

            elif isinstance(item, PictureItem):

                section_path = [
                    title
                    for _, title in section_stack
                ]

                parsed.figures.append(
                    self._convert_figure(
                        item,
                        document,
                        docling_document,
                        sequence_index,
                        section_path,
                    )
                )

        if document.document_format == DocumentFormat.PDF:

            parsed.statistics.page_count = len(
                docling_document.pages
            )

        for error in getattr(result, "errors", []):

            parsed.warnings.append(
                str(getattr(error, "error_message", error))
            )

        parsed.refresh_statistics()

        if (
            parsed.statistics.tables_requiring_recovery > 0
            or parsed.statistics.tables_unvalidated > 0
        ):

            parsed.status = ParsingStatus.PARTIAL

        parsed.statistics.processing_time_seconds = round(
            time.perf_counter() - started,
            3,
        )

        # Revalidate after populating the document.
        parsed = ParsedDocument.model_validate(
            parsed.model_dump()
        )

        logger.info(
            "Parsing completed: %s",
            parsed.statistics.model_dump(),
        )

        return parsed
