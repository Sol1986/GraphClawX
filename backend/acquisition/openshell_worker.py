"""Isolated financial document discovery and downloading."""

import argparse
import json
from datetime import date
from pathlib import Path

from backend.acquisition.eia import EIAAcquisition
from backend.acquisition.sec import SECAcquisition
from backend.acquisition.downloader import DocumentDownloader
from backend.acquisition.models import FinancialDocument


DOWNLOAD_DIR = Path("/sandbox/downloads")
CIK_HISTORY_PATH = Path("/sandbox/sec_cik_history.json")


def create_downloader():
    return DocumentDownloader(
        registry=None,
        document_dir=DOWNLOAD_DIR,
    )


def discover(args):
    downloader = create_downloader()

    if args.source == "eia":
        acquisition = EIAAcquisition(
            registry=None,
            downloader=downloader,
        )

        documents = acquisition.discover_documents(
            start_date=date.fromisoformat(args.start),
            end_date=date.fromisoformat(args.end),
        )

    else:
        acquisition = SECAcquisition(
            registry=None,
            downloader=downloader,
            cik_history_path=CIK_HISTORY_PATH,
        )

        documents = acquisition.discover_documents(
            tickers=args.tickers,
            as_of=date.fromisoformat(args.end),
            start_date=date.fromisoformat(args.start),
            latest_only=args.latest_only,
        )

    return [
        document.model_dump(mode="json")
        for document in documents
    ]


def download():
    import sys
    import tempfile

    document = FinancialDocument.model_validate_json(
        sys.stdin.read()
    )

    downloader = create_downloader()
    downloader.validate_url(document)

    directory = downloader.get_document_directory(document)

    with tempfile.NamedTemporaryFile(
        dir=directory,
        suffix=".part",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        content_hash, file_size = downloader.download_to_file(
            document,
            temporary_path,
        )

        downloader.validate_content(
            temporary_path,
            document.document_format,
        )

        final_path = directory / (
            f"{content_hash}.{document.document_format.value}"
        )

        temporary_path.replace(final_path)

        return {
            "document_id": document.document_id,
            "sandbox_path": str(final_path),
            "content_hash": content_hash,
            "file_size_bytes": file_size,
        }

    finally:
        temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    discovery = commands.add_parser("discover")

    discovery.add_argument(
        "--source",
        choices=["eia", "sec"],
        required=True,
    )

    discovery.add_argument("--start", required=True)
    discovery.add_argument("--end", required=True)

    discovery.add_argument(
        "--tickers",
        nargs="+",
        default=["XOM", "CVX", "COP"],
    )

    discovery.add_argument(
        "--latest-only",
        action="store_true",
    )

    commands.add_parser("download")

    args = parser.parse_args()

    if args.command == "discover":
        result = discover(args)
    else:
        result = download()

    print(json.dumps(result))


if __name__ == "__main__":
    main()
