
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field, HttpUrl


class DocumentSource(StrEnum):
    """Supported financial document sources."""

    EIA = "eia"
    SEC = "sec"


class DocumentType(StrEnum):
    """Supported financial document types."""

    STEO = "steo"
    FORM_10K = "10-k"
    FORM_10Q = "10-q"
    FORM_8K = "8-k"
    ANNUAL_REPORT = "annual_report"
    INVESTOR_PRESENTATION = "investor_presentation"
    OTHER = "other"


class DocumentFormat(StrEnum):
    """Supported document file formats."""

    PDF = "pdf"
    HTML = "html"


class DocumentStatus(StrEnum):
    """Document processing lifecycle."""

    DISCOVERED = "discovered"
    DOWNLOADED = "downloaded"
    PARSED = "parsed"
    EXTRACTED = "extracted"
    VALIDATED = "validated"
    PARTIALLY_PROCESSED = "partially_processed"
    INDEXED = "indexed"
    FAILED = "failed"


def utc_now() -> datetime:
    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc)


def generate_document_id(
    source: DocumentSource,
    source_identifier: str,
) -> str:
    """Generate a stable ID from the source's document identifier."""

    identity = f"{source.value}:{source_identifier}"

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


class FinancialDocument(BaseModel):
    """Standard metadata model for financial documents."""

    # Document identity
    document_id: str
    source: DocumentSource
    source_identifier: str
    document_type: DocumentType
    document_format: DocumentFormat

    # Source metadata
    title: str
    publisher: str
    source_url: HttpUrl
    publication_date: date

    # Corporate metadata
    company_name: str | None = None
    ticker: str | None = None
    cik: str | None = None

    # Financial reporting context
    reporting_period_start: date | None = None
    reporting_period_end: date | None = None

    # Local storage
    local_path: str | None = None
    content_hash: str | None = None
    file_size_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    # Processing lifecycle
    status: DocumentStatus = DocumentStatus.DISCOVERED
    ontology_version: str | None = None
    retry_count: int = Field(default=0, ge=0)
    error_message: str | None = None

    # Operational timestamps
    discovered_at: datetime = Field(
        default_factory=utc_now
    )

    downloaded_at: datetime | None = None
    processed_at: datetime | None = None

    updated_at: datetime = Field(
        default_factory=utc_now
    )
