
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


def test_discover_documents(acquisition, monkeypatch):

    monkeypatch.setenv(
        "SEC_USER_AGENT",
        "GraphClaw Research test@research.org",
    )

    def handler(request):

        if request.url.path == "/files/company_tickers.json":

            assert request.url.host == "www.sec.gov"

            return httpx.Response(
                200,
                json={
                    "0": {
                        "cik_str": 34088,
                        "ticker": "XOM",
                        "title": "Exxon Mobil Corporation",
                    }
                },
            )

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


def test_changed_company_cik(acquisition, monkeypatch):

    monkeypatch.setenv(
        "SEC_USER_AGENT",
        "GraphClaw Research test@research.org",
    )

    from copy import deepcopy

    historical = deepcopy(SUBMISSIONS)
    historical["cik"] = "0000034088"

    recent = historical["filings"]["recent"]

    # Remove Q3 from the historical reporting entity.
    for column in recent.values():
        column.pop(0)

    current = {
        "cik": "0002115436",
        "name": "ExxonMobil Holdings Corporation",
        "filings": {
            "recent": {
                "form": ["10-Q"],
                "accessionNumber": [
                    "0002115436-26-000020"
                ],
                "filingDate": ["2026-11-02"],
                "reportDate": ["2026-09-30"],
                "primaryDocument": ["xom-20260930.htm"],
            }
        },
    }

    def handler(request):

        if request.url.path == "/files/company_tickers.json":
            return httpx.Response(
                200,
                json={
                    "0": {
                        "cik_str": 2115436,
                        "ticker": "XOM",
                        "title": "ExxonMobil Holdings Corporation",
                    }
                },
            )

        if request.url.path == "/submissions/CIK0002115436.json":
            return httpx.Response(200, json=current)

        if request.url.path == "/submissions/CIK0000034088.json":
            return httpx.Response(200, json=historical)

        raise AssertionError(f"Unexpected URL: {request.url}")

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:

        acquisition.client = client

        documents = acquisition.discover_documents(
            tickers=["XOM"],
            as_of=date(2026, 12, 22),
        )

    assert len(documents) == 2

    quarterly = next(
        doc for doc in documents
        if doc.document_type == DocumentType.FORM_10Q
    )

    annual = next(
        doc for doc in documents
        if doc.document_type == DocumentType.FORM_10K
    )

    assert quarterly.cik == "0002115436"
    assert annual.cik == "0000034088"

    assert quarterly.reporting_period_end == date(
        2026, 9, 30
    )

    assert str(quarterly.source_url) == (
        "https://www.sec.gov/Archives/edgar/data/"
        "2115436/000211543626000020/xom-20260930.htm"
    )


def test_cik_history_persistence(acquisition, tmp_path):

    acquisition.cik_history_path = (
        tmp_path / "sec_cik_history.json"
    )

    acquisition._ticker_registry = {
        "0": {
            "ticker": "XOM",
            "cik_str": 2115436,
        }
    }

    assert acquisition.resolve_company_ciks("XOM") == [
        "0002115436",
        "0000034088",
    ]

    # Simulate another future reporting entity change.
    acquisition._ticker_registry = {
        "0": {
            "ticker": "XOM",
            "cik_str": 9999999,
        }
    }

    assert acquisition.resolve_company_ciks("XOM") == [
        "0009999999",
        "0002115436",
        "0000034088",
    ]


def test_missing_current_cik(acquisition):

    acquisition._ticker_registry = {
        "0": {
            "ticker": "CVX",
            "cik_str": 93410,
        }
    }

    with pytest.raises(ValueError, match="no current CIK"):

        acquisition.resolve_company_ciks("XOM")