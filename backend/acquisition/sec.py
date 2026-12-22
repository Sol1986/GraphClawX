
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date
from urllib.parse import quote
from pathlib import Path
import tempfile

import httpx

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
    FinancialDocument,
    generate_document_id,
)

from backend.acquisition.registry import DocumentRegistry

from backend.acquisition.downloader import (
    DocumentDownloader,
)


COMPANIES = {
    "XOM": {
        "name": "Exxon Mobil Corporation",
        "cik": "0000034088",
    },
    "CVX": {
        "name": "Chevron Corporation",
        "cik": "0000093410",
    },
    "COP": {
        "name": "ConocoPhillips",
        "cik": "0001163165",
    },
}


FORM_TYPES = {
    "10-K": DocumentType.FORM_10K,
    "10-Q": DocumentType.FORM_10Q,
}


SUBMISSIONS_BASE = (
    "https://data.sec.gov/submissions"
)

ARCHIVES_BASE = (
    "https://www.sec.gov/Archives/edgar/data"
)

COMPANY_TICKERS_URL = (
    "https://www.sec.gov/files/company_tickers.json"
)


class SECAcquisition:
    """Discover and acquire SEC financial filings."""

    def __init__(
        self,
        registry: DocumentRegistry,
        downloader: DocumentDownloader | None = None,
        client: httpx.Client | None = None,
        cik_history_path: Path | None = None,
    ) -> None:

        self.registry = registry

        self.downloader = (
            downloader
            or DocumentDownloader(registry)
        )

        self.client = client
        self.cik_history_path = cik_history_path
        self._ticker_registry = None

    def get_headers(self) -> dict[str, str]:
        """Return SEC-compliant request headers."""

        user_agent = os.getenv(
            "SEC_USER_AGENT",
            "",
        ).strip()

        if (
            not user_agent
            or "example.com" in user_agent
            or "@" not in user_agent
        ):
            raise ValueError(
                "Configure SEC_USER_AGENT in .env "
                "with your contact email."
            )

        return {
            "User-Agent": user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }

    @staticmethod
    def normalize_cik(value: str | int) -> str:
        """Normalize a SEC CIK to ten digits."""

        value = str(value).strip()

        if not value.isascii() or not value.isdigit():
            raise ValueError(f"Invalid SEC CIK: {value}")

        if not 0 < int(value) < 10**10:
            raise ValueError(f"Invalid SEC CIK: {value}")

        return value.zfill(10)

    def get_company_tickers(self) -> dict:
        """Retrieve the current SEC ticker registry."""

        if self._ticker_registry is not None:
            return self._ticker_registry

        owns_client = self.client is None

        client = self.client or httpx.Client(
            timeout=60,
            follow_redirects=False,
        )

        try:
            time.sleep(0.5)

            response = client.get(
                COMPANY_TICKERS_URL,
                headers=self.get_headers(),
                follow_redirects=False,
            )

            response.raise_for_status()

            payload = response.json()

            if not isinstance(payload, dict) or not payload:
                raise ValueError(
                    "Invalid SEC company ticker registry."
                )

            self._ticker_registry = payload

            return payload

        finally:
            if owns_client:
                client.close()

    def load_cik_history(self) -> dict:
        """Load previously discovered company identifiers."""

        if (
            self.cik_history_path is None
            or not self.cik_history_path.exists()
        ):
            return {}

        history = json.loads(
            self.cik_history_path.read_text(
                encoding="utf-8"
            )
        )

        if not isinstance(history, dict):
            raise ValueError("Invalid CIK history.")

        return history

    def save_cik_history(self, history: dict) -> None:
        """Persist company identifiers for future discovery."""

        if self.cik_history_path is None:
            return

        path = self.cik_history_path
        path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)

            json.dump(history, temporary, indent=2)

        try:
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)

    def resolve_company_ciks(
        self,
        ticker: str,
    ) -> list[str]:
        """Resolve current and historical SEC identifiers."""

        ticker = ticker.upper()

        if ticker not in COMPANIES:
            raise ValueError(
                f"Unsupported company: {ticker}"
            )

        registry = self.get_company_tickers()

        current_ciks = [
            self.normalize_cik(entry["cik_str"])
            for entry in registry.values()
            if entry["ticker"].upper() == ticker
        ]

        if not current_ciks:
            raise ValueError(
                f"SEC ticker registry contains no "
                f"current CIK for {ticker}."
            )

        history = self.load_cik_history()

        historical_ciks = [
            self.normalize_cik(cik)
            for cik in history.get(ticker, [])
        ]

        original_cik = self.normalize_cik(
            COMPANIES[ticker]["cik"]
        )

        ciks = list(dict.fromkeys(
            current_ciks
            + historical_ciks
            + [original_cik]
        ))

        history[ticker] = ciks

        self.save_cik_history(history)

        return ciks

    def get_submissions(
        self,
        ticker: str,
        cik: str | None = None,
    ) -> dict:
        """Retrieve a company's SEC submissions."""

        ticker = ticker.upper()

        if ticker not in COMPANIES:
            raise ValueError(
                f"Unsupported company: {ticker}"
            )

        cik = self.normalize_cik(
            cik or COMPANIES[ticker]["cik"]
        )

        url = (
            f"{SUBMISSIONS_BASE}/CIK{cik}.json"
        )

        owns_client = self.client is None

        client = self.client or httpx.Client(
            timeout=60,
            follow_redirects=False,
        )

        try:

            # Conservative request pacing.
            time.sleep(0.5)

            response = client.get(
                url,
                headers=self.get_headers(),
                follow_redirects=False,
            )

            response.raise_for_status()

            return response.json()

        finally:

            if owns_client:
                client.close()

    def parse_submissions(
        self,
        ticker: str,
        submissions: dict,
        as_of: date,
        forms: tuple[str, ...] = ("10-K", "10-Q"),
        latest_only: bool = True,
        start_date: date | None = None,
        cik: str | None = None,
    ) -> list[FinancialDocument]:
        """Convert SEC filing metadata into documents."""

        ticker = ticker.upper()

        if ticker not in COMPANIES:
            raise ValueError(
                f"Unsupported company: {ticker}"
            )

        company = COMPANIES[ticker]

        cik = self.normalize_cik(
            cik or submissions.get("cik") or company["cik"]
        )

        if submissions.get("cik") is not None:
            if self.normalize_cik(submissions["cik"]) != cik:
                raise ValueError(
                    "SEC submissions CIK does not match "
                    "the requested company identifier."
                )

        company_name = (
            submissions.get("name")
            or company["name"]
        )

        recent = submissions["filings"]["recent"]

        required_columns = (
            "form",
            "accessionNumber",
            "filingDate",
            "reportDate",
            "primaryDocument",
        )

        lengths = {
            len(recent[column])
            for column in required_columns
        }

        if len(lengths) != 1:
            raise ValueError(
                "SEC filing metadata columns "
                "have inconsistent lengths."
            )

        documents = []

        for (
            form,
            accession,
            filing_date,
            report_date,
            primary_document,
        ) in zip(
            recent["form"],
            recent["accessionNumber"],
            recent["filingDate"],
            recent["reportDate"],
            recent["primaryDocument"],
        ):

            if form not in forms:
                continue

            if form not in FORM_TYPES:
                continue

            published = date.fromisoformat(
                filing_date
            )

            if published > as_of:
                continue

            if start_date and published < start_date:
                continue

            if not primary_document:
                continue

            if not primary_document.lower().endswith(
                (".htm", ".html")
            ):
                continue

            accession_clean = accession.replace(
                "-",
                "",
            )

            if not (
                accession_clean.isdigit()
                and len(accession_clean) == 18
            ):
                continue

            if (
                "/" in primary_document
                or "\\" in primary_document
                or primary_document in {".", ".."}
            ):
                continue

            document_url = (
                f"{ARCHIVES_BASE}/"
                f"{int(cik)}/"
                f"{accession_clean}/"
                f"{quote(primary_document, safe='')}"
            )

            period_end = (
                date.fromisoformat(report_date)
                if report_date
                else None
            )

            source_identifier = accession

            document_id = generate_document_id(
                DocumentSource.SEC,
                source_identifier,
            )

            document = FinancialDocument(
                document_id=document_id,
                source=DocumentSource.SEC,
                source_identifier=source_identifier,
                document_type=FORM_TYPES[form],
                document_format=DocumentFormat.HTML,
                title=(
                    f"{company_name} {form} "
                    f"({report_date or filing_date})"
                ),
                publisher=company_name,
                source_url=document_url,
                publication_date=published,
                company_name=company_name,
                ticker=ticker,
                cik=cik,
                reporting_period_end=period_end,
            )

            documents.append(document)

        # Sort newest filings first.
        documents.sort(
            key=lambda doc: doc.publication_date,
            reverse=True,
        )

        # Remove duplicate accession numbers.
        unique_documents = {}

        for document in documents:
            unique_documents.setdefault(
                document.document_id,
                document,
            )

        documents = list(
            unique_documents.values()
        )

        if latest_only:

            selected = {}

            for document in documents:

                selected.setdefault(
                    document.document_type,
                    document,
                )

            documents = list(
                selected.values()
            )

        return documents

    def discover_documents(
        self,
        tickers: list[str],
        as_of: date,
        latest_only: bool = True,
        start_date: date | None = None,
    ) -> list[FinancialDocument]:
        """Discover filings across current and historical CIKs."""

        if start_date and start_date > as_of:
            raise ValueError(
                "Start date cannot exceed as-of date."
            )

        documents = []

        for ticker in dict.fromkeys(
            ticker.upper() for ticker in tickers
        ):
            company_documents = []

            ciks = self.resolve_company_ciks(ticker)

            for cik in ciks:

                submissions = self.get_submissions(
                    ticker=ticker,
                    cik=cik,
                )

                discovered = self.parse_submissions(
                    ticker=ticker,
                    submissions=submissions,
                    as_of=as_of,
                    latest_only=False,
                    start_date=start_date,
                    cik=cik,
                )

                company_documents.extend(discovered)

            company_documents.sort(
                key=lambda doc: doc.publication_date,
                reverse=True,
            )

            unique_documents = {}

            for document in company_documents:
                unique_documents.setdefault(
                    document.document_id,
                    document,
                )

            company_documents = list(
                unique_documents.values()
            )

            if latest_only:

                selected = {}

                for document in company_documents:
                    selected.setdefault(
                        document.document_type,
                        document,
                    )

                company_documents = list(
                    selected.values()
                )

            documents.extend(company_documents)

        return documents

    def acquire_documents(
        self,
        tickers: list[str],
        as_of: date,
        latest_only: bool = True,
        start_date: date | None = None,
        refresh_existing: bool = False,
    ) -> dict:
        """Download discovered SEC filings."""

        documents = self.discover_documents(
            tickers=tickers,
            as_of=as_of,
            latest_only=latest_only,
            start_date=start_date,
        )

        summary = {
            "discovered": len(documents),
            "downloaded": 0,
            "revised": 0,
            "unchanged": 0,
            "skipped": 0,
            "failed": 0,
            "documents": [],
        }

        for document in documents:

            existing = self.registry.get_document(
                document.document_id
            )

            if (
                existing is not None
                and existing.content_hash
                and not refresh_existing
            ):

                summary["skipped"] += 1

                summary["documents"].append({
                    "title": document.title,
                    "result": "already_downloaded",
                    "document_id": document.document_id,
                })

                continue

            try:

                result = self.downloader.download(
                    document
                )

                if (
                    existing is None
                    or not existing.content_hash
                ):
                    outcome = "downloaded"

                elif (
                    existing.content_hash
                    != result.content_hash
                ):
                    outcome = "revised"

                else:
                    outcome = "unchanged"

                summary[outcome] += 1

                summary["documents"].append({
                    "title": result.title,
                    "ticker": result.ticker,
                    "result": outcome,
                    "document_id": result.document_id,
                    "publication_date": (
                        result.publication_date.isoformat()
                    ),
                    "local_path": result.local_path,
                    "content_hash": result.content_hash,
                    "file_size_bytes": (
                        result.file_size_bytes
                    ),
                })

            except Exception as exc:

                summary["failed"] += 1

                summary["documents"].append({
                    "title": document.title,
                    "result": "failed",
                    "error": str(exc),
                })

        return summary


def main() -> None:

    parser = argparse.ArgumentParser(
        description="Acquire SEC financial filings."
    )

    parser.add_argument(
        "--tickers",
        nargs="+",
        default=list(COMPANIES),
        choices=list(COMPANIES),
    )

    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=date.today(),
    )

    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        default=None,
    )

    parser.add_argument(
        "--all-filings",
        action="store_true",
    )

    parser.add_argument(
        "--discover-only",
        action="store_true",
    )

    parser.add_argument(
        "--refresh-existing",
        action="store_true",
    )

    args = parser.parse_args()

    registry = DocumentRegistry()

    acquisition = SECAcquisition(registry)

    if args.discover_only:

        documents = acquisition.discover_documents(
            tickers=args.tickers,
            as_of=args.as_of,
            latest_only=not args.all_filings,
            start_date=args.start,
        )

        output = [
            document.model_dump(mode="json")
            for document in documents
        ]

    else:

        output = acquisition.acquire_documents(
            tickers=args.tickers,
            as_of=args.as_of,
            latest_only=not args.all_filings,
            start_date=args.start,
            refresh_existing=args.refresh_existing,
        )

    print(json.dumps(output, indent=2))

    if isinstance(output, dict) and output["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
