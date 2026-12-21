
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from backend.acquisition.models import (
    DocumentFormat,
    DocumentSource,
    FinancialDocument,
)
from backend.acquisition.registry import DocumentRegistry


PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_DOCUMENT_DIR = (
    PROJECT_ROOT / "data" / "documents"
)

DOWNLOAD_TIMEOUT = float(
    os.getenv("DOWNLOAD_TIMEOUT_SECONDS", "60")
)

MAX_RETRIES = int(
    os.getenv("DOWNLOAD_MAX_RETRIES", "3")
)

MAX_SIZE_BYTES = int(
    os.getenv("DOWNLOAD_MAX_SIZE_MB", "100")
) * 1024 * 1024


ALLOWED_HOSTS = {
    DocumentSource.EIA: {
        "www.eia.gov",
        "eia.gov",
    },
    DocumentSource.SEC: {
        "www.sec.gov",
        "sec.gov",
        "data.sec.gov",
    },
}


class DownloadError(Exception):
    """Document acquisition failure."""


class DocumentValidationError(DownloadError):
    """Downloaded document failed validation."""


def is_retryable_error(exc: BaseException) -> bool:
    """Retry only transient network or HTTP failures."""

    if isinstance(
        exc,
        (httpx.TimeoutException, httpx.NetworkError),
    ):
        return True

    if isinstance(exc, httpx.HTTPStatusError):

        status = exc.response.status_code

        return status in {
            408,
            429,
            500,
            502,
            503,
            504,
        }

    return False


class DocumentDownloader:
    """Download and preserve financial source documents."""

    def __init__(
        self,
        registry: DocumentRegistry,
        document_dir: str | Path = DEFAULT_DOCUMENT_DIR,
        client: httpx.Client | None = None,
    ) -> None:

        self.registry = registry
        self.document_dir = Path(document_dir).resolve()
        self.client = client

        self.document_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._last_sec_request = 0.0

    def validate_url(
        self,
        document: FinancialDocument,
    ) -> None:
        """Restrict downloads to approved HTTPS sources."""

        parsed = urlparse(str(document.source_url))

        if parsed.scheme != "https":
            raise DownloadError(
                "Only HTTPS document URLs are allowed."
            )

        if parsed.username or parsed.password:
            raise DownloadError(
                "URL credentials are not allowed."
            )

        if parsed.port not in (None, 443):
            raise DownloadError(
                "Non-standard HTTPS ports are not allowed."
            )

        allowed = ALLOWED_HOSTS.get(
            document.source,
            set(),
        )

        if parsed.hostname not in allowed:
            raise DownloadError(
                f"Unapproved source host: {parsed.hostname}"
            )

    def get_headers(
        self,
        document: FinancialDocument,
    ) -> dict[str, str]:
        """Return source-specific HTTP headers."""

        if document.source == DocumentSource.SEC:

            user_agent = os.getenv(
                "SEC_USER_AGENT",
                "",
            ).strip()

            if (
                not user_agent
                or "example.com" in user_agent
                or "@" not in user_agent
            ):
                raise DownloadError(
                    "Configure SEC_USER_AGENT in .env "
                    "with a valid contact email."
                )

        else:
            user_agent = f"python-httpx/{httpx.__version__}"

        return {
            "User-Agent": user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate",
        }

    def apply_rate_limit(
        self,
        source: DocumentSource,
    ) -> None:
        """Apply conservative SEC request pacing."""

        if source != DocumentSource.SEC:
            return

        elapsed = (
            time.monotonic() - self._last_sec_request
        )

        if elapsed < 0.5:
            time.sleep(0.5 - elapsed)

        self._last_sec_request = time.monotonic()

    def get_document_directory(
        self,
        document: FinancialDocument,
    ) -> Path:
        """Create a safe source-specific storage directory."""

        safe_identifier = re.sub(
            r"[^a-zA-Z0-9._-]",
            "_",
            document.source_identifier,
        )

        if safe_identifier in {"", ".", ".."}:
            raise DownloadError(
                "Invalid document identifier."
            )

        directory = (
            self.document_dir
            / document.source.value
            / safe_identifier
        ).resolve()

        if not directory.is_relative_to(
            self.document_dir
        ):
            raise DownloadError(
                "Invalid document storage path."
            )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        return directory

    def validate_content(
        self,
        file_path: Path,
        document_format: DocumentFormat,
    ) -> None:
        """Perform basic file-format validation."""

        with file_path.open("rb") as file:
            sample = file.read(8192)

        if not sample:
            raise DocumentValidationError(
                "Downloaded file is empty."
            )

        if document_format == DocumentFormat.PDF:

            if not sample.startswith(b"%PDF-"):
                raise DocumentValidationError(
                    "Downloaded file is not a valid PDF."
                )

        elif document_format == DocumentFormat.HTML:

            sample = sample.lower()

            html_markers = (
                b"<html",
                b"<!doctype html",
                b"<head",
                b"<body",
            )

            if not any(
                marker in sample
                for marker in html_markers
            ):
                raise DocumentValidationError(
                    "Downloaded file is not recognized as HTML."
                )

    @retry(
        retry=retry_if_exception(is_retryable_error),
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(
            multiplier=2,
            min=2,
            max=30,
        ),
        reraise=True,
    )
    def download_to_file(
        self,
        document: FinancialDocument,
        temporary_path: Path,
    ) -> tuple[str, int]:
        """Stream a document and calculate its content hash."""

        self.apply_rate_limit(document.source)

        hasher = hashlib.sha256()
        total_bytes = 0

        owns_client = self.client is None

        client = self.client or httpx.Client(
            timeout=DOWNLOAD_TIMEOUT,
            follow_redirects=False,
        )

        try:

            with client.stream(
                "GET",
                str(document.source_url),
                headers=self.get_headers(document),
                follow_redirects=False,
            ) as response:

                response.raise_for_status()

                content_length = response.headers.get(
                    "content-length"
                )

                if (
                    content_length
                    and int(content_length) > MAX_SIZE_BYTES
                ):
                    raise DownloadError(
                        "Document exceeds maximum file size."
                    )

                with temporary_path.open("wb") as file:

                    for chunk in response.iter_bytes():

                        total_bytes += len(chunk)

                        if total_bytes > MAX_SIZE_BYTES:
                            raise DownloadError(
                                "Document exceeds maximum file size."
                            )

                        file.write(chunk)
                        hasher.update(chunk)

        finally:

            if owns_client:
                client.close()

        return hasher.hexdigest(), total_bytes

    def download(
        self,
        document: FinancialDocument,
    ) -> FinancialDocument:
        """Download a document and register its revision."""

        self.validate_url(document)

        self.registry.register_document(document)

        temporary_path = None

        try:

            directory = self.get_document_directory(
                document
            )

            with tempfile.NamedTemporaryFile(
                dir=directory,
                suffix=".part",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

            content_hash, file_size = (
                self.download_to_file(
                    document,
                    temporary_path,
                )
            )

            self.validate_content(
                temporary_path,
                document.document_format,
            )

            extension = document.document_format.value

            final_path = directory / (
                f"{content_hash}.{extension}"
            )

            # Atomically publish the validated download.
            temporary_path.replace(final_path)

            try:
                stored_path = str(
                    final_path.relative_to(PROJECT_ROOT)
                )
            except ValueError:
                stored_path = str(final_path)

            return self.registry.record_download(
                document_id=document.document_id,
                local_path=stored_path,
                content_hash=content_hash,
                file_size_bytes=file_size,
            )

        except Exception as exc:

            # Preserve an already downloaded revision if
            # a later remote refresh fails.
            existing = self.registry.get_document(
                document.document_id
            )

            if existing is not None and not existing.content_hash:

                self.registry.mark_failed(
                    document.document_id,
                    str(exc),
                )

            raise

        finally:

            if (
                temporary_path is not None
                and temporary_path.exists()
            ):
                temporary_path.unlink()
