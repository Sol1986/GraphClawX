
from __future__ import annotations

import hashlib
import logging
import os
import tempfile

from pathlib import Path

import pymupdf

from pydantic import BaseModel, Field

from backend.acquisition.models import (
    FinancialDocument,
    DocumentFormat,
)

from backend.parsing.models import (
    ParsedDocument,
    TableQualityStatus,
)


logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_IMAGE_ROOT = (
    PROJECT_ROOT / "data" / "processed"
)


class TableRenderingError(Exception):
    pass


# ============================================================
# Rendered image metadata
# ============================================================


class RenderedPage(BaseModel):

    document_id: str
    content_hash: str

    page_number: int = Field(ge=1)

    image_path: str
    image_hash: str

    dpi: int = Field(ge=72, le=400)

    width_pixels: int = Field(gt=0)
    height_pixels: int = Field(gt=0)

    file_size_bytes: int = Field(gt=0)

    table_ids: list[str] = Field(
        default_factory=list
    )


class RenderingResult(BaseModel):

    document_id: str
    content_hash: str

    images: list[RenderedPage] = Field(
        default_factory=list
    )

    errors: dict[str, str] = Field(
        default_factory=dict
    )


# ============================================================
# Table image renderer
# ============================================================


class TableRenderer:

    def __init__(
        self,
        output_root: Path = DEFAULT_IMAGE_ROOT,
        dpi: int = 250,
    ):

        if not 72 <= dpi <= 400:
            raise ValueError(
                "DPI must be between 72 and 400"
            )

        self.output_root = Path(
            output_root
        ).resolve()

        self.dpi = dpi

    # ========================================================
    # Path and revision validation
    # ========================================================

    @staticmethod
    def _resolve_pdf(
        document: FinancialDocument,
    ) -> Path:

        if document.document_format != DocumentFormat.PDF:
            raise TableRenderingError(
                "PDF rendering requires a PDF document"
            )

        if not document.local_path:
            raise TableRenderingError(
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
            raise TableRenderingError(
                "Source path is outside the document directory"
            )

        if not path.is_file():
            raise TableRenderingError(
                f"PDF not found: {path}"
            )

        if not document.content_hash:
            raise TableRenderingError(
                "Document has no content hash"
            )

        with path.open("rb") as file:

            actual_hash = hashlib.file_digest(
                file,
                "sha256",
            ).hexdigest()

        if actual_hash != document.content_hash:
            raise TableRenderingError(
                "Source PDF revision does not match "
                "the registered content hash"
            )

        return path

    def _get_image_directory(
        self,
        document: FinancialDocument,
    ) -> Path:

        directory = (
            self.output_root
            / document.source.value
            / document.source_identifier
            / document.content_hash
            / "recovery_images"
        ).resolve()

        if not directory.is_relative_to(
            self.output_root
        ):
            raise TableRenderingError(
                "Image directory escapes output root"
            )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        return directory

    @staticmethod
    def _relative_path(path: Path) -> str:

        if path.is_relative_to(PROJECT_ROOT):
            return str(
                path.relative_to(PROJECT_ROOT)
            )

        return str(path)

    # ========================================================
    # Render an individual PDF page
    # ========================================================

    def _render_page(
        self,
        pdf: pymupdf.Document,
        document: FinancialDocument,
        page_number: int,
        table_ids: list[str],
        output_directory: Path,
    ) -> RenderedPage:

        if not 1 <= page_number <= len(pdf):

            raise TableRenderingError(
                f"Invalid page number: {page_number}"
            )

        # PyMuPDF uses zero-based page indexing.
        page = pdf[page_number - 1]

        image_path = (
            output_directory
            / f"page_{page_number:03d}_{self.dpi}dpi.png"
        )

        # Render in RGB without an alpha channel.
        pixmap = page.get_pixmap(
            dpi=self.dpi,
            colorspace=pymupdf.csRGB,
            alpha=False,
        )

        image_bytes = pixmap.tobytes("png")

        image_hash = hashlib.sha256(
            image_bytes
        ).hexdigest()

        # Write atomically to avoid incomplete image files.
        temporary_path = None

        try:

            with tempfile.NamedTemporaryFile(
                dir=output_directory,
                suffix=".part",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                temporary_file.write(image_bytes)

            os.replace(
                temporary_path,
                image_path,
            )

        finally:

            if temporary_path is not None:
                temporary_path.unlink(
                    missing_ok=True
                )

        logger.info(
            "Rendered page %s: %s x %s pixels",
            page_number,
            pixmap.width,
            pixmap.height,
        )

        return RenderedPage(
            document_id=document.document_id,
            content_hash=document.content_hash,
            page_number=page_number,
            image_path=self._relative_path(
                image_path
            ),
            image_hash=image_hash,
            dpi=self.dpi,
            width_pixels=pixmap.width,
            height_pixels=pixmap.height,
            file_size_bytes=len(image_bytes),
            table_ids=sorted(set(table_ids)),
        )

    # ========================================================
    # Render all pages requiring table recovery
    # ========================================================

    def render_recovery_pages(
        self,
        parsed: ParsedDocument,
    ) -> RenderingResult:

        document = parsed.document

        result = RenderingResult(
            document_id=document.document_id,
            content_hash=parsed.content_hash,
        )

        if document.content_hash != parsed.content_hash:

            raise TableRenderingError(
                "Parsed document revision mismatch"
            )

        recovery_tables = [
            table
            for table in parsed.tables
            if table.quality.status == (
                TableQualityStatus.RECOVERY_REQUIRED
            )
        ]

        if not recovery_tables:
            return result

        if document.document_format != DocumentFormat.PDF:

            for table in recovery_tables:

                result.errors[table.table_id] = (
                    "HTML table image recovery "
                    "is not implemented"
                )

            return result

        # Group tables by source page.
        # Multiple failed tables on the same page
        # require only one rendered image.
        page_tables: dict[int, list[str]] = {}

        for table in recovery_tables:

            pages = {
                reference.page_number
                for reference in table.provenance
                if reference.page_number is not None
            }

            if not pages:

                result.errors[table.table_id] = (
                    "Table has no PDF page provenance"
                )

                continue

            for page_number in pages:

                page_tables.setdefault(
                    page_number,
                    [],
                ).append(table.table_id)

        if not page_tables:
            return result

        pdf_path = self._resolve_pdf(document)

        output_directory = (
            self._get_image_directory(document)
        )

        # Open the PDF once for the entire rendering batch.
        with pymupdf.open(pdf_path) as pdf:

            for page_number, table_ids in sorted(
                page_tables.items()
            ):

                try:

                    rendered = self._render_page(
                        pdf=pdf,
                        document=document,
                        page_number=page_number,
                        table_ids=table_ids,
                        output_directory=output_directory,
                    )

                    result.images.append(rendered)

                except Exception as exc:

                    logger.warning(
                        "Page %s rendering failed: %s",
                        page_number,
                        exc,
                    )

                    for table_id in table_ids:

                        previous = result.errors.get(
                            table_id,
                            "",
                        )

                        message = (
                            f"Page {page_number}: {exc}"
                        )

                        result.errors[table_id] = (
                            f"{previous}; {message}"
                            if previous
                            else message
                        )

        return result
