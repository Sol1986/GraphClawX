
from datetime import date

import pytest

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
    DocumentStatus,
    FinancialDocument,
    generate_document_id,
)

from backend.acquisition.registry import DocumentRegistry


@pytest.fixture
def registry(tmp_path):

    return DocumentRegistry(
        tmp_path / "test_registry.db"
    )


@pytest.fixture
def document():

    return FinancialDocument(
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


def test_register_document(registry, document):

    assert registry.register_document(document) is True

    assert registry.document_exists(
        document.document_id
    )


def test_duplicate_registration(registry, document):

    assert registry.register_document(document) is True

    assert registry.register_document(document) is False

    assert registry.get_statistics()["total_documents"] == 1


def test_get_document(registry, document):

    registry.register_document(document)

    retrieved = registry.get_document(
        document.document_id
    )

    assert retrieved == document


def test_record_download(registry, document):

    registry.register_document(document)

    updated = registry.record_download(
        document_id=document.document_id,
        local_path="data/documents/nov26_hash001.pdf",
        content_hash="hash001",
        file_size_bytes=1024,
    )

    assert updated.status == DocumentStatus.DOWNLOADED
    assert updated.content_hash == "hash001"

    assert len(
        registry.get_revisions(document.document_id)
    ) == 1


def test_duplicate_download(registry, document):

    registry.register_document(document)

    downloaded = registry.record_download(
        document.document_id,
        "data/documents/nov26_hash001.pdf",
        "hash001",
        1024,
    )

    downloaded.status = DocumentStatus.INDEXED

    registry.update_document(downloaded)

    updated = registry.record_download(
        document.document_id,
        "data/documents/nov26_hash001.pdf",
        "hash001",
        1024,
    )

    assert updated.status == DocumentStatus.INDEXED

    assert len(
        registry.get_revisions(document.document_id)
    ) == 1


def test_document_revision(registry, document):

    registry.register_document(document)

    original = registry.record_download(
        document.document_id,
        "data/documents/nov26_hash001.pdf",
        "hash001",
        1024,
    )

    original.status = DocumentStatus.INDEXED
    original.ontology_version = "1.0"

    registry.update_document(original)

    revised = registry.record_download(
        document.document_id,
        "data/documents/nov26_hash002.pdf",
        "hash002",
        2048,
    )

    assert revised.status == DocumentStatus.DOWNLOADED
    assert revised.content_hash == "hash002"
    assert revised.ontology_version is None

    revisions = registry.get_revisions(
        document.document_id
    )

    assert len(revisions) == 2
    assert revisions[0]["content_hash"] == "hash001"
    assert revisions[1]["content_hash"] == "hash002"


def test_mark_failed(registry, document):

    registry.register_document(document)

    registry.mark_failed(
        document.document_id,
        "Download timed out",
    )

    failed = registry.get_document(
        document.document_id
    )

    assert failed.status == DocumentStatus.FAILED
    assert failed.retry_count == 1
    assert failed.error_message == "Download timed out"


def test_list_documents(registry, document):

    registry.register_document(document)

    results = registry.list_documents(
        status=DocumentStatus.DISCOVERED,
        source=DocumentSource.EIA,
    )

    assert len(results) == 1

    assert results[0].document_id == document.document_id


def test_statistics(registry, document):

    registry.register_document(document)

    stats = registry.get_statistics()

    assert stats["total_documents"] == 1
    assert stats["total_revisions"] == 0
    assert stats["by_status"]["discovered"] == 1
    assert stats["by_source"]["eia"] == 1


def test_registry_persistence(registry, document):

    registry.register_document(document)

    reopened = DocumentRegistry(registry.db_path)

    assert reopened.document_exists(
        document.document_id
    )
