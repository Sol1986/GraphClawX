
from __future__ import annotations

import argparse
import json
import time

from backend.acquisition.models import (
    DocumentStatus,
    FinancialDocument,
)

from backend.acquisition.registry import DocumentRegistry

from backend.parsing.models import (
    ParsedDocument,
    ParsingStatus,
    TableQualityAssessment,
    TableQualityIssue,
    TableQualityStatus,
    utc_now,
)

from backend.parsing.parser import DocumentParser
from backend.parsing.storage import DocumentStorage
from backend.parsing.table_validator import TableValidator

from backend.parsing.table_recovery import (
    TableRecoveryManager,
)


class ParsingPipelineError(Exception):
    """Document parsing pipeline failure."""


class DocumentParsingPipeline:
    """Coordinate parsing, validation, storage and recovery."""

    def __init__(
        self,
        registry: DocumentRegistry | None = None,
        storage: DocumentStorage | None = None,
        parser: DocumentParser | None = None,
        validator: TableValidator | None = None,
        use_gpu: bool = True,
        num_threads: int = 8,
    ) -> None:

        self.registry = registry or DocumentRegistry()

        self.storage = storage or DocumentStorage()

        self.validator = validator or TableValidator()

        self._parser = parser

        self.use_gpu = use_gpu
        self.num_threads = num_threads

        self.recovery = TableRecoveryManager(
            registry=self.registry,
            storage=self.storage,
            validator=self.validator,
        )

    # ========================================================
    # Lazy parser initialization
    # ========================================================

    @property
    def parser(self) -> DocumentParser:

        if self._parser is None:

            self._parser = DocumentParser(
                use_gpu=self.use_gpu,
                num_threads=self.num_threads,
            )

        return self._parser

    # ========================================================
    # Retrieve registered document
    # ========================================================

    def _get_document(
        self,
        document_id: str,
    ) -> FinancialDocument:

        document = self.registry.get_document(
            document_id
        )

        if document is None:
            raise ParsingPipelineError(
                f"Document is not registered: {document_id}"
            )

        if not document.content_hash:
            raise ParsingPipelineError(
                "Document has no downloaded revision"
            )

        if not document.local_path:
            raise ParsingPipelineError(
                "Document has no registered local file"
            )

        return document

    # ========================================================
    # Identify tables that cannot use PDF vision recovery
    # ========================================================

    def _quarantine_unsupported_tables(
        self,
        parsed: ParsedDocument,
    ) -> ParsedDocument:

        updated = parsed.model_copy(deep=True)

        for table in updated.tables:

            if (
                table.quality.status
                != TableQualityStatus.RECOVERY_REQUIRED
            ):
                continue

            pages = {
                reference.page_number
                for reference in table.provenance
                if reference.page_number is not None
            }

            supported = (
                updated.document.document_format.value
                == "pdf"
                and len(pages) == 1
            )

            if supported:
                continue

            reason = (
                "Current vision recovery supports "
                "single-page PDF tables only"
            )

            table.quality = TableQualityAssessment(
                status=TableQualityStatus.QUARANTINED,
                issues=[
                    *table.quality.issues,
                    TableQualityIssue(
                        code="UNSUPPORTED_RECOVERY",
                        message=reason,
                        requires_recovery=False,
                    ),
                ],
                validated_at=utc_now(),
            )

        updated.refresh_statistics()

        return updated

    # ========================================================
    # Status recalculation
    # ========================================================
    def _refresh_parsing_status(
        self,
        parsed: ParsedDocument,
    ) -> ParsedDocument:

        parsed.refresh_statistics()

        if (
            parsed.status == ParsingStatus.FAILED
            or parsed.native_conversion_status
            == ParsingStatus.FAILED
        ):
            parsed.status = ParsingStatus.FAILED
            return parsed

        incomplete_tables = any(
            table.quality.status in {
                TableQualityStatus.UNVALIDATED,
                TableQualityStatus.RECOVERY_REQUIRED,
                TableQualityStatus.QUARANTINED,
            }
            for table in parsed.tables
        )

        native_partial = (
            parsed.native_conversion_status
            == ParsingStatus.PARTIAL
        )

        legacy_partial = (
            parsed.native_conversion_status is None
            and parsed.status == ParsingStatus.PARTIAL
        )

        if (
            incomplete_tables
            or native_partial
            or legacy_partial
            or parsed.errors
        ):
            parsed.status = ParsingStatus.PARTIAL
        else:
            parsed.status = ParsingStatus.SUCCESS

        return parsed

    # ========================================================
    # Determine document parsing readiness
    # ========================================================

    def _determine_status(
        self,
        parsed: ParsedDocument,
    ) -> DocumentStatus:

        if parsed.status == ParsingStatus.FAILED:
            return DocumentStatus.FAILED

        unresolved = {
            TableQualityStatus.UNVALIDATED,
            TableQualityStatus.RECOVERY_REQUIRED,
            TableQualityStatus.QUARANTINED,
        }

        if any(
            table.quality.status in unresolved
            for table in parsed.tables
        ):
            return DocumentStatus.PARTIALLY_PROCESSED

        if parsed.errors:
            return DocumentStatus.PARTIALLY_PROCESSED

        if parsed.status == ParsingStatus.PARTIAL:
            return DocumentStatus.PARTIALLY_PROCESSED

        return DocumentStatus.PARSED

    # ========================================================
    # Persist status for current revision only
    # ========================================================

    def _update_registry_status(
        self,
        document: FinancialDocument,
        status: DocumentStatus,
        error_message: str | None = None,
    ) -> FinancialDocument:

        protected_statuses = {
            DocumentStatus.EXTRACTED,
            DocumentStatus.VALIDATED,
            DocumentStatus.INDEXED,
        }

        with self.registry.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                """
                SELECT metadata_json
                FROM documents
                WHERE document_id = ?
                """,
                (document.document_id,),
            ).fetchone()

            if row is None:
                raise ParsingPipelineError(
                    "Document no longer exists"
                )

            current = FinancialDocument.model_validate_json(
                row["metadata_json"]
            )

            if current.content_hash != document.content_hash:
                raise ParsingPipelineError(
                    "Document revision changed during processing"
                )

            if current.status in protected_statuses:
                return current

            current.status = status
            current.error_message = error_message

            if status == DocumentStatus.FAILED:
                current.retry_count += 1

            elif status == DocumentStatus.PARSED:
                current.error_message = None

            self.registry._update_document(
                connection,
                current,
            )

        return current

    # ========================================================
    # Build compact processing response
    # ========================================================

    def _build_result(
        self,
        document: FinancialDocument,
        parsed: ParsedDocument,
        action: str,
        elapsed_seconds: float = 0,
        recovery_registration: dict | None = None,
    ) -> dict:

        parsed.refresh_statistics()

        unresolved_tables = [
            table
            for table in parsed.tables
            if table.quality.status in {
                TableQualityStatus.UNVALIDATED,
                TableQualityStatus.RECOVERY_REQUIRED,
            }
        ]

        quarantined_tables = [
            table
            for table in parsed.tables
            if table.quality.status
            == TableQualityStatus.QUARANTINED
        ]

        extraction_ready = (
            parsed.status != ParsingStatus.FAILED
            and bool(
                any(
                    block.text.strip()
                    for block in parsed.text_blocks
                )
                or any(
                    table.quality.status in {
                        TableQualityStatus.PASSED,
                        TableQualityStatus.RECOVERED,
                    }
                    and any(
                        not cell.uncertain
                        and cell.raw_text
                        and cell.raw_text.strip()
                        for cell in table.cells
                    )
                    for table in parsed.tables
                )
            )
        )

        return {
            "document_id": document.document_id,
            "content_hash": document.content_hash,
            "title": document.title,
            "source": document.source.value,
            "document_type": document.document_type.value,
            "document_status": document.status.value,
            "parsing_status": parsed.status.value,
            "action": action,
            "extraction_ready": extraction_ready,
            "complete_document": (
                document.status == DocumentStatus.PARSED
            ),
            "statistics": (
                parsed.statistics.model_dump(mode="json")
            ),
            "unresolved_table_count": len(
                unresolved_tables
            ),
            "quarantined_table_count": len(
                quarantined_tables
            ),
            "unresolved_table_ids": [
                table.table_id
                for table in unresolved_tables
            ],
            "quarantined_table_ids": [
                table.table_id
                for table in quarantined_tables
            ],
            "recovery_registration": recovery_registration,
            "warning_count": len(parsed.warnings),
            "error_count": len(parsed.errors),
            "elapsed_seconds": round(
                elapsed_seconds,
                3,
            ),
        }

    # ========================================================
    # Process one document
    # ========================================================

    def process_document(
        self,
        document_id: str,
    ) -> dict:

        started = time.perf_counter()

        document = self._get_document(document_id)

        protected_statuses = {
            DocumentStatus.EXTRACTED,
            DocumentStatus.VALIDATED,
            DocumentStatus.INDEXED,
        }

        if document.status in protected_statuses:

            return {
                "document_id": document_id,
                "title": document.title,
                "document_status": document.status.value,
                "action": "skipped",
                "reason": (
                    "Document has already entered "
                    "knowledge graph processing"
                ),
            }

        # Reuse an existing valid processed revision.
        # Do not run Docling again unnecessarily.

        if self.storage.exists(document):

            result = self.finalize_document(
                document_id
            )

            result["action"] = "reused"

            result["elapsed_seconds"] = round(
                time.perf_counter() - started,
                3,
            )

            return result

        try:

            # Stage 1: Parse original financial document.

            parsed = self.parser.parse(document)

            if parsed.status == ParsingStatus.FAILED:
                raise ParsingPipelineError(
                    "; ".join(parsed.errors)
                    or "Document parser failed"
                )

            # Stage 2: Validate extracted tables.

            parsed = self.validator.validate_document(
                parsed
            )

            # Stage 3: Quarantine unsupported recoveries.

            parsed = (
                self._quarantine_unsupported_tables(
                    parsed
                )
            )

            parsed = self._refresh_parsing_status(parsed)

            # Stage 4: Verify revision and persist bundle.

            with self.registry.connection() as connection:

                connection.execute("BEGIN IMMEDIATE")

                row = connection.execute(
                    """
                    SELECT metadata_json
                    FROM documents
                    WHERE document_id = ?
                    """,
                    (document_id,),
                ).fetchone()

                if row is None:
                    raise ParsingPipelineError(
                        "Document no longer exists"
                    )

                current = (
                    FinancialDocument.model_validate_json(
                        row["metadata_json"]
                    )
                )

                if (
                    current.content_hash
                    != document.content_hash
                ):
                    raise ParsingPipelineError(
                        "Document revision changed"
                    )

                if current.status in protected_statuses:
                    raise ParsingPipelineError(
                        "Document has advanced downstream"
                    )

                # Another worker may have saved the
                # same revision while parsing.

                if not self.storage.exists(current):
                    self.storage.save(parsed)

        except Exception as error:

            try:

                self._update_registry_status(
                    document,
                    DocumentStatus.FAILED,
                    error_message=str(error)[:4000],
                )

            except ParsingPipelineError:
                # Never mark a newer revision as failed.
                pass

            raise ParsingPipelineError(
                f"Unable to process document "
                f"{document_id}: {error}"
            ) from error

        # Stage 5: Register recovery requests and update
        # the document's persistent processing status.

        result = self.finalize_document(
            document_id
        )

        result["action"] = "processed"

        result["elapsed_seconds"] = round(
            time.perf_counter() - started,
            3,
        )

        return result

    # ========================================================
    # Finalize document after parsing or table recovery
    # ========================================================

    def finalize_document(
        self,
        document_id: str,
    ) -> dict:

        document = self._get_document(
            document_id
        )

        if not self.storage.exists(document):
            raise ParsingPipelineError(
                "No valid processed document bundle"
            )

        parsed = self.storage.load(document)

        previous_status = parsed.status

        parsed = self._refresh_parsing_status(parsed)

        if parsed.status != previous_status:
            self.storage.save(parsed)

        registration = (
            self.recovery.register_recoveries(
                parsed
            )
        )

        status = self._determine_status(
            parsed
        )

        document = self._update_registry_status(
            document,
            status,
        )

        return self._build_result(
            document=document,
            parsed=parsed,
            action="finalized",
            recovery_registration=registration,
        )

    # ========================================================
    # Process bounded batch of downloaded documents
    # ========================================================

    def process_pending_documents(
        self,
        limit: int = 3,
        retry_failed: bool = False,
        max_retries: int = 3,
    ) -> dict:

        if not 1 <= limit <= 20:
            raise ValueError(
                "Batch limit must be between 1 and 20"
            )

        if not 1 <= max_retries <= 10:
            raise ValueError(
                "Maximum retries must be between 1 and 10"
            )

        started = time.perf_counter()

        documents = self.registry.list_documents(
            status=DocumentStatus.DOWNLOADED
        )

        if retry_failed:

            failed_documents = (
                self.registry.list_documents(
                    status=DocumentStatus.FAILED
                )
            )

            documents.extend(
                [
                    document
                    for document in failed_documents
                    if (
                        document.retry_count < max_retries
                        and document.content_hash
                        and document.local_path
                    )
                ]
            )

        # Process oldest reports first so the initial
        # financial dataset is built chronologically.

        documents.sort(
            key=lambda document: (
                document.publication_date,
                document.document_id,
            )
        )

        selected = documents[:limit]

        results = []
        errors = []

        for document in selected:

            try:

                result = self.process_document(
                    document.document_id
                )

                results.append(result)

            except Exception as error:

                errors.append({
                    "document_id": document.document_id,
                    "title": document.title,
                    "error": str(error)[:2000],
                })

        return {
            "selected_count": len(selected),
            "successful_count": len(results),
            "failed_count": len(errors),
            "remaining_candidates": max(
                0,
                len(documents) - len(selected),
            ),
            "results": results,
            "errors": errors,
            "elapsed_seconds": round(
                time.perf_counter() - started,
                3,
            ),
        }

    # ========================================================
    # Retrieve document processing status
    # ========================================================

    def get_document_status(
        self,
        document_id: str,
    ) -> dict:

        document = self._get_document(
            document_id
        )

        if not self.storage.exists(document):

            return {
                "document_id": document_id,
                "title": document.title,
                "content_hash": document.content_hash,
                "document_status": document.status.value,
                "processed_bundle_available": False,
                "extraction_ready": False,
                "retry_count": document.retry_count,
                "error": document.error_message,
            }

        parsed = self.storage.load(document)

        result = self._build_result(
            document=document,
            parsed=parsed,
            action="status",
        )

        result["processed_bundle_available"] = True

        return result

    # ========================================================
    # Retrieve overall pipeline statistics
    # ========================================================

    def get_pipeline_statistics(self) -> dict:

        return {
            "document_registry": (
                self.registry.get_statistics()
            ),
            "table_recovery": (
                self.recovery.get_statistics()
            ),
        }


# ============================================================
# Local command-line interface
# ============================================================

def main() -> None:

    argument_parser = argparse.ArgumentParser(
        description="GraphClaw document parsing pipeline"
    )

    argument_parser.add_argument(
        "--cpu",
        action="store_true",
        help="Use CPU instead of CUDA",
    )

    argument_parser.add_argument(
        "--threads",
        type=int,
        default=8,
    )

    commands = argument_parser.add_subparsers(
        dest="command",
        required=True,
    )

    process_command = commands.add_parser("process")

    process_command.add_argument(
        "document_id"
    )

    batch_command = commands.add_parser("batch")

    batch_command.add_argument(
        "--limit",
        type=int,
        default=3,
    )

    batch_command.add_argument(
        "--retry-failed",
        action="store_true",
    )

    finalize_command = commands.add_parser("finalize")

    finalize_command.add_argument(
        "document_id"
    )

    status_command = commands.add_parser("status")

    status_command.add_argument(
        "document_id"
    )

    commands.add_parser("statistics")

    pipeline = DocumentParsingPipeline(
        use_gpu=not argument_parser.parse_args().cpu,
        num_threads=argument_parser.parse_args().threads,
    )

    arguments = argument_parser.parse_args()

    if arguments.command == "process":

        result = pipeline.process_document(
            arguments.document_id
        )

    elif arguments.command == "batch":

        result = pipeline.process_pending_documents(
            limit=arguments.limit,
            retry_failed=arguments.retry_failed,
        )

    elif arguments.command == "finalize":

        result = pipeline.finalize_document(
            arguments.document_id
        )

    elif arguments.command == "status":

        result = pipeline.get_document_status(
            arguments.document_id
        )

    else:

        result = pipeline.get_pipeline_statistics()

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
