
from datetime import date

import httpx
import pytest

from backend.acquisition.sec import SECAcquisition

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
)

from backend.acquisition.registry import DocumentRegistry


SUBMISSIONS = {
    "name": "Exxon Mobil Corporation",
    "filings": {
        "recent": {
            "form": [
                "10-Q",
                "10-Q",
                "10-Q",
                "10-K",
                "8-K",
            ],
            "accessionNumber": [
                "0000034088-26-000005",
                "0000034088-26-000004",
                "0000034088-26-000003",
                "0000034088-26-000002",
                "0000034088-26-000001",
            ],
            "filingDate": [
                "2026-11-05",
                "2026-08-05",
                "2026-05-05",
                "2026-02-20",
                "2026-01-15",
            ],
            "reportDate": [
                "2026-09-30",
                "2026-06-30",
                "2026-03-31",
                "2025-12-31",
                "2026-01-15",
            ],
            "primaryDocument": [
                "q3.htm",
                "q2.htm",
                "q1.htm",
                "annual.htm",
                "event.htm",
            ],
        }
    },
}


@pytest.fixture
def acquisition(tmp_path):

    registry = DocumentRegistry(
        tmp_path / "registry.db"
    )

    return SECAcquisition(registry)


def test_latest_filings(acquisition):

    documents = acquisition.parse_submissions(
        ticker="XOM",
        submissions=SUBMISSIONS,
        as_of=date(2026, 11, 30),
    )

    assert len(documents) == 2

    assert {
        doc.document_type
        for doc in documents
    } == {
        DocumentType.FORM_10K,
        DocumentType.FORM_10Q,
    }


def test_latest_quarter(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 11, 30),
    )

    quarterly = next(
        doc for doc in documents
        if doc.document_type == DocumentType.FORM_10Q
    )

    assert quarterly.reporting_period_end == (
        date(2026, 9, 30)
    )


def test_as_of_filter(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 9, 30),
    )

    quarterly = next(
        doc for doc in documents
        if doc.document_type == DocumentType.FORM_10Q
    )

    assert quarterly.reporting_period_end == (
        date(2026, 6, 30)
    )


def test_all_filings(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 11, 30),
        latest_only=False,
    )

    assert len(documents) == 4


def test_start_date_filter(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 11, 30),
        latest_only=False,
        start_date=date(2026, 7, 1),
    )

    assert len(documents) == 2


def test_document_metadata(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 11, 30),
    )

    document = documents[0]

    assert document.source == DocumentSource.SEC

    assert document.document_format == (
        DocumentFormat.HTML
    )

    assert document.ticker == "XOM"

    assert document.cik == "0000034088"


def test_document_url(acquisition):

    documents = acquisition.parse_submissions(
        "XOM",
        SUBMISSIONS,
        date(2026, 11, 30),
    )

    assert str(documents[0].source_url) == (
        "https://www.sec.gov/Archives/edgar/data/"
        "34088/000003408826000005/q3.htm"
    )


def test_unsupported_company(acquisition):

    with pytest.raises(ValueError):

        acquisition.parse_submissions(
            "UNKNOWN",
            SUBMISSIONS,
            date(2026, 11, 30),
        )


def test_discover_documents(
    acquisition,
    monkeypatch,
):

    monkeypatch.setenv(
        "SEC_USER_AGENT",
        "GraphClaw Research test@research.org",
    )

    def handler(request):

        assert request.url.host == "data.sec.gov"

        assert request.url.path == (
            "/submissions/CIK0000034088.json"
        )

        return httpx.Response(
            200,
            json=SUBMISSIONS,
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        acquisition.client = client

        documents = acquisition.discover_documents(
            tickers=["XOM"],
            as_of=date(2026, 11, 30),
        )

    assert len(documents) == 2
