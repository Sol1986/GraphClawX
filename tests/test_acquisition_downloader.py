
import hashlib
from datetime import date
from pathlib import Path

import httpx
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

from backend.acquisition.downloader import (
    DocumentDownloader,
    DownloadError,
    DocumentValidationError,
)


PDF_CONTENT = b"%PDF-1.7\nGraphClaw test document\n%%EOF"

REVISED_CONTENT = b"%PDF-1.7\nRevised test document\n%%EOF"


@pytest.fixture
def registry(tmp_path):

    return DocumentRegistry(
        tmp_path / "registry.db"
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


def make_client(content, status_code=200):

    def handler(request):

        return httpx.Response(
            status_code,
            content=content,
        )

    return httpx.Client(
        transport=httpx.MockTransport(handler)
    )


def test_successful_download(
    registry,
    document,
    tmp_path,
):

    with make_client(PDF_CONTENT) as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        result = downloader.download(document)

    expected_hash = hashlib.sha256(
        PDF_CONTENT
    ).hexdigest()

    assert result.status == DocumentStatus.DOWNLOADED
    assert result.content_hash == expected_hash
    assert result.file_size_bytes == len(PDF_CONTENT)

    assert Path(result.local_path).exists()


def test_duplicate_download(
    registry,
    document,
    tmp_path,
):

    with make_client(PDF_CONTENT) as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        first = downloader.download(document)

        first.status = DocumentStatus.INDEXED

        registry.update_document(first)

        second = downloader.download(document)

    assert second.status == DocumentStatus.INDEXED

    assert len(
        registry.get_revisions(document.document_id)
    ) == 1


def test_revised_document(
    registry,
    document,
    tmp_path,
):

    with make_client(PDF_CONTENT) as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        original = downloader.download(document)

    with make_client(REVISED_CONTENT) as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        revised = downloader.download(document)

    assert original.content_hash != revised.content_hash

    assert original.local_path != revised.local_path

    assert Path(original.local_path).exists()
    assert Path(revised.local_path).exists()

    assert len(
        registry.get_revisions(document.document_id)
    ) == 2


def test_invalid_pdf(
    registry,
    document,
    tmp_path,
):

    with make_client(b"<html>Error page</html>") as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        with pytest.raises(DocumentValidationError):

            downloader.download(document)

    failed = registry.get_document(
        document.document_id
    )

    assert failed.status == DocumentStatus.FAILED


def test_unapproved_domain(
    registry,
    document,
    tmp_path,
):

    document = FinancialDocument.model_validate({
        **document.model_dump(),
        "source_url": "https://example.com/document.pdf",
    })

    downloader = DocumentDownloader(
        registry,
        tmp_path / "documents",
    )

    with pytest.raises(DownloadError):

        downloader.download(document)


def test_http_failure(
    registry,
    document,
    tmp_path,
):

    with make_client(b"Not found", 404) as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        with pytest.raises(httpx.HTTPStatusError):

            downloader.download(document)

    failed = registry.get_document(
        document.document_id
    )

    assert failed.status == DocumentStatus.FAILED

    assert failed.retry_count == 1


def test_temporary_file_cleanup(
    registry,
    document,
    tmp_path,
):

    with make_client(b"Invalid PDF") as client:

        downloader = DocumentDownloader(
            registry,
            tmp_path / "documents",
            client,
        )

        with pytest.raises(DocumentValidationError):

            downloader.download(document)

    remaining = list(
        (tmp_path / "documents").rglob("*.part")
    )

    assert remaining == []
