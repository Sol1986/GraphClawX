
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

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


ARCHIVE_URL = (
    "https://www.eia.gov/outlooks/steo/outlook.php"
)

PUBLISHER = "U.S. Energy Information Administration"

MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

PDF_PATTERN = re.compile(
    r"/outlooks/steo/archives/"
    r"([a-z]{3})(\d{2})\.pdf$",
    re.IGNORECASE,
)

DATE_PATTERN = re.compile(
    r"\b\d{1,2}/\d{1,2}/\d{4}\b"
)


class EIAAcquisition:
    """Discover and acquire EIA STEO reports."""

    def __init__(
        self,
        registry: DocumentRegistry,
        downloader: DocumentDownloader | None = None,
        client: httpx.Client | None = None,
    ) -> None:

        self.registry = registry

        self.downloader = (
            downloader
            or DocumentDownloader(registry)
        )

        self.client = client

    def parse_archive(
        self,
        html: str,
    ) -> list[FinancialDocument]:
        """Extract document metadata from the EIA archive."""

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        documents = {}

        for link in soup.find_all("a", href=True):

            url = urljoin(
                ARCHIVE_URL,
                link["href"],
            )

            parsed = urlparse(url)

            if parsed.scheme != "https":
                continue

            if parsed.hostname not in {
                "www.eia.gov",
                "eia.gov",
            }:
                continue

            if (
                parsed.username
                or parsed.password
                or parsed.port not in (None, 443)
            ):
                continue

            match = PDF_PATTERN.fullmatch(
                parsed.path
            )

            if match is None:
                continue

            month_code = match.group(1).lower()

            month = MONTHS.get(month_code)

            if month is None:
                continue

            row = link.find_parent("tr")

            if row is None:
                continue

            row_text = row.get_text(
                " ",
                strip=True,
            )

            date_match = DATE_PATTERN.search(
                row_text
            )

            if date_match is None:
                continue

            publication_date = datetime.strptime(
                date_match.group(),
                "%m/%d/%Y",
            ).date()

            year = publication_date.year

            # Ensure the release date agrees with
            # the month and year in the PDF filename.
            if publication_date.month != month:
                continue

            if year % 100 != int(match.group(2)):
                continue

            source_identifier = (
                f"steo-{year}-{month:02d}"
            )

            document_id = generate_document_id(
                DocumentSource.EIA,
                source_identifier,
            )

            month_name = publication_date.strftime(
                "%B"
            )

            clean_url = (
                f"https://{parsed.hostname}"
                f"{parsed.path}"
            )

            document = FinancialDocument(
                document_id=document_id,
                source=DocumentSource.EIA,
                source_identifier=source_identifier,
                document_type=DocumentType.STEO,
                document_format=DocumentFormat.PDF,
                title=(
                    f"{month_name} {year} "
                    "Short-Term Energy Outlook"
                ),
                publisher=PUBLISHER,
                source_url=clean_url,
                publication_date=publication_date,
            )

            documents[document_id] = document

        return sorted(
            documents.values(),
            key=lambda doc: doc.publication_date,
        )

    def discover_documents(
        self,
        start_date: date,
        end_date: date | None = None,
    ) -> list[FinancialDocument]:
        """Discover reports within a publication date range."""

        end_date = end_date or date.today()

        if start_date > end_date:
            raise ValueError(
                "Start date must precede or equal end date."
            )

        owns_client = self.client is None

        client = self.client or httpx.Client(
            timeout=60,
            follow_redirects=False,
        )

        try:

            response = client.get(
                ARCHIVE_URL,
                headers={
                    "User-Agent": (
                        f"python-httpx/{httpx.__version__}"
                    )
                },
                follow_redirects=False,
            )

            response.raise_for_status()

            documents = self.parse_archive(
                response.text
            )

        finally:

            if owns_client:
                client.close()

        if not documents:
            raise RuntimeError(
                "No STEO reports found in EIA archive. "
                "The archive structure may have changed."
            )

        return [
            document
            for document in documents
            if start_date
            <= document.publication_date
            <= end_date
        ]

    def acquire_documents(
        self,
        start_date: date,
        end_date: date | None = None,
        refresh_existing: bool = False,
    ) -> dict:
        """Download new reports and optionally check revisions."""

        documents = self.discover_documents(
            start_date,
            end_date,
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
    """Command-line entry point."""

    parser = argparse.ArgumentParser(
        description="Acquire EIA STEO reports."
    )

    parser.add_argument(
        "--start",
        required=True,
        type=date.fromisoformat,
        help="Start date (YYYY-MM-DD)",
    )

    parser.add_argument(
        "--end",
        type=date.fromisoformat,
        default=date.today(),
        help="End date (YYYY-MM-DD)",
    )

    parser.add_argument(
        "--discover-only",
        action="store_true",
        help="Discover documents without downloading.",
    )

    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Download existing reports to detect revisions.",
    )

    args = parser.parse_args()

    registry = DocumentRegistry()

    acquisition = EIAAcquisition(registry)

    if args.discover_only:

        documents = acquisition.discover_documents(
            args.start,
            args.end,
        )

        output = [
            document.model_dump(mode="json")
            for document in documents
        ]

    else:

        output = acquisition.acquire_documents(
            start_date=args.start,
            end_date=args.end,
            refresh_existing=args.refresh_existing,
        )

    print(json.dumps(output, indent=2))

    if isinstance(output, dict) and output["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
