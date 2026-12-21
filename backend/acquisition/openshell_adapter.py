"""Host-side integration with the isolated OpenShell acquisition worker."""

from __future__ import annotations

import hashlib
import logging
import json
import os
import re
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from backend.acquisition.downloader import (
    DocumentDownloader,
    MAX_SIZE_BYTES,
    PROJECT_ROOT,
)
from backend.acquisition.eia import EIAAcquisition
from backend.acquisition.sec import SECAcquisition
from backend.acquisition.models import (
    DocumentSource,
    DocumentFormat,
    DocumentType,
    DocumentStatus,
    FinancialDocument,
    generate_document_id,
)
from backend.acquisition.registry import DocumentRegistry


SANDBOX = "graphclaw-acquire"
PYTHON = "/opt/acquisition-venv/bin/python"
WORKER = "backend.acquisition.openshell_worker"


def run_worker(args, payload=None):
    command = [
        "openshell", "sandbox", "exec", SANDBOX,
        "--workdir", "/sandbox",
        "--no-tty", "--no-login-shell",
    ]

    # Only pass the SEC contact identification, never
    # the complete host environment or .env file.
    if (
        "--source" in args and "sec" in args
    ) or (
        payload and payload.get("source") == "sec"
    ):
        user_agent = os.getenv("SEC_USER_AGENT", "").strip()

        if not user_agent or "@" not in user_agent:
            raise RuntimeError("SEC_USER_AGENT is not configured")

        command += ["--env", f"SEC_USER_AGENT={user_agent}"]

    command += ["--", PYTHON, "-m", WORKER, *args]

    result = subprocess.run(
        command,
        input=json.dumps(payload) if payload else "",
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )

    return json.loads(result.stdout)


class OpenShellDownloader(DocumentDownloader):
    """Download remotely and validate locally before registration."""

    def download(self, document: FinancialDocument):
        self.validate_url(document)

        expected_id = generate_document_id(
            document.source,
            document.source_identifier,
        )

        if document.document_id != expected_id:
            raise ValueError("Invalid document identity")

        self.registry.register_document(document)

        try:
            result = run_worker(
                ["download"],
                document.model_dump(mode="json"),
            )

            if result["document_id"] != document.document_id:
                raise ValueError("Document ID mismatch")

            content_hash = result["content_hash"]
            size = result["file_size_bytes"]

            if not re.fullmatch(r"[a-f0-9]{64}", content_hash):
                raise ValueError("Invalid SHA-256 checksum")

            if not isinstance(size, int) or not 0 < size <= MAX_SIZE_BYTES:
                raise ValueError("Invalid file size")

            identifier = re.sub(
                r"[^a-zA-Z0-9._-]",
                "_",
                document.source_identifier,
            )

            filename = (
                f"{content_hash}.{document.document_format.value}"
            )

            expected_path = (
                f"/sandbox/downloads/{document.source.value}/"
                f"{identifier}/{filename}"
            )

            if result["sandbox_path"] != expected_path:
                raise ValueError("Unexpected sandbox file path")

            directory = self.get_document_directory(document)

            with tempfile.TemporaryDirectory(
                dir=directory,
                prefix=".transfer-",
            ) as staging:

                subprocess.run(
                    [
                        "openshell", "sandbox", "download",
                        SANDBOX,
                        expected_path,
                        staging + "/",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=180,
                    check=True,
                )

                temporary = Path(staging) / filename

                if temporary.is_symlink() or not temporary.is_file():
                    raise ValueError("Invalid transferred file")

                if temporary.stat().st_size != size:
                    raise ValueError("Transferred file size mismatch")

                with temporary.open("rb") as file:
                    actual_hash = hashlib.file_digest(
                        file, "sha256"
                    ).hexdigest()

                if actual_hash != content_hash:
                    raise ValueError("Transferred checksum mismatch")

                self.validate_content(
                    temporary,
                    document.document_format,
                )

                final_path = directory / filename
                temporary.replace(final_path)

            try:
                stored_path = str(
                    final_path.relative_to(PROJECT_ROOT)
                )
            except ValueError:
                stored_path = str(final_path)

            registered = self.registry.record_download(
                document_id=document.document_id,
                local_path=stored_path,
                content_hash=content_hash,
                file_size_bytes=size,
            )

            # Remove the temporary sandbox copy only after
            # successful host storage and registry updates.
            try:
                subprocess.run(
                    [
                        "openshell", "sandbox", "exec",
                        SANDBOX,
                        "--no-tty", "--no-login-shell",
                        "--", "rm", "-f", "--", expected_path,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
            except Exception:
                logging.getLogger(__name__).warning(
                    "Sandbox cleanup failed for document %s",
                    document.document_id,
                )

            return registered

        except Exception as exc:
            existing = self.registry.get_document(
                document.document_id
            )

            if existing is not None and not existing.content_hash:
                self.registry.mark_failed(
                    document.document_id,
                    str(exc),
                )

            raise


def validate_discovery(records, source):
    documents = []

    for record in records:
        document = FinancialDocument.model_validate(record)

        if document.source != source:
            raise ValueError("Unexpected document source")

        if document.document_id != generate_document_id(
            document.source,
            document.source_identifier,
        ):
            raise ValueError("Invalid document identity")

        if source == DocumentSource.EIA:
            if (
                document.document_format != DocumentFormat.PDF
                or document.document_type != DocumentType.STEO
            ):
                raise ValueError("Unexpected EIA document type")

        elif (
            document.document_format != DocumentFormat.HTML
            or document.document_type not in {
                DocumentType.FORM_10K,
                DocumentType.FORM_10Q,
            }
        ):
            raise ValueError("Unexpected SEC document type")

        document = document.model_copy(update={
            "status": DocumentStatus.DISCOVERED,
            "local_path": None,
            "content_hash": None,
            "file_size_bytes": None,
            "ontology_version": None,
            "processed_at": None,
            "downloaded_at": None,
            "retry_count": 0,
            "error_message": None,
        })

        documents.append(document)

    return documents


class OpenShellEIAAcquisition(EIAAcquisition):

    def __init__(self, registry=None):
        registry = registry or DocumentRegistry()

        super().__init__(
            registry=registry,
            downloader=OpenShellDownloader(registry),
        )

    def discover_documents(
        self,
        start_date: date,
        end_date: date | None = None,
    ):
        end_date = end_date or date.today()

        records = run_worker([
            "discover",
            "--source", "eia",
            "--start", start_date.isoformat(),
            "--end", end_date.isoformat(),
        ])

        documents = validate_discovery(
            records, DocumentSource.EIA
        )

        for document in documents:
            self.downloader.validate_url(document)

            if not start_date <= document.publication_date <= end_date:
                raise ValueError("Unexpected publication date")

        return documents


class OpenShellSECAcquisition(SECAcquisition):

    def __init__(self, registry=None):
        registry = registry or DocumentRegistry()

        super().__init__(
            registry=registry,
            downloader=OpenShellDownloader(registry),
        )

    def discover_documents(
        self,
        tickers,
        as_of,
        latest_only=True,
        start_date=None,
    ):
        args = [
            "discover",
            "--source", "sec",
            "--start", (start_date or date.min).isoformat(),
            "--end", as_of.isoformat(),
            "--tickers", *tickers,
        ]

        if latest_only:
            args.append("--latest-only")

        records = run_worker(args)

        documents = validate_discovery(
            records, DocumentSource.SEC
        )

        for document in documents:
            self.downloader.validate_url(document)

            if document.ticker not in tickers:
                raise ValueError("Unexpected company ticker")

            if not (start_date or date.min) <= document.publication_date <= as_of:
                raise ValueError("Unexpected publication date")

        return documents
