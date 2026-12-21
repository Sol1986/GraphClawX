
from datetime import date

import httpx
import pytest

from backend.acquisition.eia import EIAAcquisition

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
)

from backend.acquisition.registry import DocumentRegistry


ARCHIVE_HTML = """
<html>
<body>
<table>
    <tr>
        <td>September 2026</td>
        <td>09/09/2026</td>
        <td>
            <a href="archives/sep26.pdf">
                sep26.pdf
            </a>
        </td>
    </tr>
    <tr>
        <td>October 2026</td>
        <td>10/06/2026</td>
        <td>
            <a href="archives/oct26.pdf">
                oct26.pdf
            </a>
        </td>
    </tr>
    <tr>
        <td>November 2026</td>
        <td>11/10/2026</td>
        <td>
            <a href="archives/nov26.pdf">
                nov26.pdf
            </a>
        </td>
    </tr>
    <tr>
        <td>December 2026</td>
        <td>12/08/2026</td>
        <td>
            <a href="archives/dec26.pdf">
                dec26.pdf
            </a>
        </td>
    </tr>
</table>
</body>
</html>
"""


@pytest.fixture
def acquisition(tmp_path):

    registry = DocumentRegistry(
        tmp_path / "registry.db"
    )

    return EIAAcquisition(registry)


def test_parse_archive(acquisition):

    documents = acquisition.parse_archive(
        ARCHIVE_HTML
    )

    assert len(documents) == 4

    assert documents[0].source_identifier == (
        "steo-2026-09"
    )

    assert documents[-1].source_identifier == (
        "steo-2026-12"
    )


def test_document_metadata(acquisition):

    documents = acquisition.parse_archive(
        ARCHIVE_HTML
    )

    november = documents[2]

    assert november.source == DocumentSource.EIA

    assert november.document_type == (
        DocumentType.STEO
    )

    assert november.document_format == (
        DocumentFormat.PDF
    )

    assert november.publication_date == (
        date(2026, 11, 10)
    )

    assert str(november.source_url) == (
        "https://www.eia.gov/outlooks/"
        "steo/archives/nov26.pdf"
    )


def test_date_range_filter(acquisition):

    def handler(request):

        return httpx.Response(
            200,
            text=ARCHIVE_HTML,
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        acquisition.client = client

        documents = acquisition.discover_documents(
            start_date=date(2026, 9, 1),
            end_date=date(2026, 11, 30),
        )

    assert len(documents) == 3

    assert all(
        document.publication_date.month != 12
        for document in documents
    )


def test_duplicate_archive_links(acquisition):

    documents = acquisition.parse_archive(
        ARCHIVE_HTML + ARCHIVE_HTML
    )

    assert len(documents) == 4


def test_unapproved_source_link(acquisition):

    html = """
    <table>
        <tr>
            <td>November 2026</td>
            <td>11/10/2026</td>
            <td>
                <a href="https://example.com/outlooks/steo/archives/nov26.pdf">
                    nov26.pdf
                </a>
            </td>
        </tr>
    </table>
    """

    assert acquisition.parse_archive(html) == []


def test_invalid_date_range(acquisition):

    with pytest.raises(ValueError):

        acquisition.discover_documents(
            start_date=date(2026, 12, 1),
            end_date=date(2026, 9, 1),
        )


def test_empty_archive(acquisition):

    def handler(request):

        return httpx.Response(
            200,
            text="<html>No reports</html>",
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        acquisition.client = client

        with pytest.raises(RuntimeError):

            acquisition.discover_documents(
                start_date=date(2026, 9, 1),
                end_date=date(2026, 11, 30),
            )
