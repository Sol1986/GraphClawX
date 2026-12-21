
from datetime import date

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
    DocumentStatus,
    FinancialDocument,
    generate_document_id,
)


def test_document_id_is_deterministic():

    first_id = generate_document_id(
        DocumentSource.EIA,
        "steo-2026-11",
    )

    second_id = generate_document_id(
        DocumentSource.EIA,
        "steo-2026-11",
    )

    assert first_id == second_id


def test_different_documents_have_different_ids():

    november_id = generate_document_id(
        DocumentSource.EIA,
        "steo-2026-11",
    )

    december_id = generate_document_id(
        DocumentSource.EIA,
        "steo-2026-12",
    )

    assert november_id != december_id


def test_financial_document_creation():

    document = FinancialDocument(
        document_id=generate_document_id(
            DocumentSource.EIA,
            "steo-2026-11",
        ),
        source=DocumentSource.EIA,
        source_identifier="steo-2026-11",
        document_type=DocumentType.STEO,
        document_format=DocumentFormat.PDF,
        title="November 2026 Short-Term Energy Outlook",
        publisher="U.S. Energy Information Administration",
        source_url=(
            "https://www.eia.gov/outlooks/"
            "steo/archives/nov26.pdf"
        ),
        publication_date=date(2026, 11, 10),
    )

    assert document.status == DocumentStatus.DISCOVERED
    assert document.source == DocumentSource.EIA
    assert document.content_hash is None
    assert document.retry_count == 0


def test_document_serialization():

    document = FinancialDocument(
        document_id=generate_document_id(
            DocumentSource.EIA,
            "steo-2026-11",
        ),
        source=DocumentSource.EIA,
        source_identifier="steo-2026-11",
        document_type=DocumentType.STEO,
        document_format=DocumentFormat.PDF,
        title="November 2026 STEO",
        publisher="EIA",
        source_url=(
            "https://www.eia.gov/outlooks/"
            "steo/archives/nov26.pdf"
        ),
        publication_date=date(2026, 11, 10),
    )

    serialized = document.model_dump_json()

    restored = FinancialDocument.model_validate_json(
        serialized
    )

    assert restored == document
