# GraphClawX: Quick Test

Reproduce the three-page ExxonMobil Q1 2025 earnings release processing demonstration.

## 1. Clone and configure

```bash
git clone https://github.com/Sol1986/GraphClawX.git
cd GraphClawX
uv sync
```

Complete the Neo4j, OpenClaw, MCP and OpenShell setup in [README.md](../README.md) before continuing. Run the following commands from the repository root.

## 2. Download the source PDF

[ExxonMobil Q1 2025 Earnings Release (PDF)](https://d1io3yog0oux5.cloudfront.net/_910a9e0a0201653a8458a28966f10068/exxonmobil/news/2025-05-02_ExxonMobil_Announces_First_Quarter_2025_1184.pdf)

Save the downloaded file in the repository root as `exxonmobil-q1-2025.pdf`.

## 3. Create the three-page excerpt

```bash
uv run python - <<'PY'
import pymupdf
from pathlib import Path

output = Path("data/documents/exxonmobil-q1-2025-test-excerpt.pdf")
output.parent.mkdir(parents=True, exist_ok=True)

with pymupdf.open("exxonmobil-q1-2025.pdf") as source:
    with pymupdf.open() as excerpt:
        excerpt.insert_pdf(source, from_page=0, to_page=2)
        excerpt.save(str(output))

print(f"Test document created: {output}")
PY
```

## 4. Register the test document

GraphClawX uses a persistent document registry rather than automatically scanning local folders.

```bash
uv run python - <<'PY'
import hashlib
from datetime import date
from pathlib import Path

from backend.acquisition.models import (
    DocumentSource,
    DocumentType,
    DocumentFormat,
    FinancialDocument,
    generate_document_id,
)
from backend.acquisition.registry import DocumentRegistry

path = Path(
    "data/documents/exxonmobil-q1-2025-test-excerpt.pdf"
).resolve()

source = DocumentSource.SEC
identifier = "test-exxonmobil-q1-2025-earnings-pages-1-3"
document_id = generate_document_id(source, identifier)

document = FinancialDocument(
    document_id=document_id,
    source=source,
    source_identifier=identifier,
    document_type=DocumentType.OTHER,
    document_format=DocumentFormat.PDF,
    title="ExxonMobil Q1 2025 Earnings Release (Test Excerpt, Pages 1-3)",
    publisher="ExxonMobil",
    source_url="https://d1io3yog0oux5.cloudfront.net/_910a9e0a0201653a8458a28966f10068/exxonmobil/news/2025-05-02_ExxonMobil_Announces_First_Quarter_2025_1184.pdf",
    publication_date=date(2025, 5, 2),
    company_name="Exxon Mobil Corporation",
    ticker="XOM",
    cik="0000034088",
    reporting_period_start=date(2025, 1, 1),
    reporting_period_end=date(2025, 3, 31),
)

registry = DocumentRegistry()
registry.register_document(document)

registered = registry.record_download(
    document_id=document_id,
    local_path=str(path),
    content_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
    file_size_bytes=path.stat().st_size,
)

print("Document registered successfully.")
print(f"Document ID: {document_id}")
print(f"Status: {registered.status.value}")
PY
```

**Note:** SEC classification is a test-only compatibility workaround because the current registry supports SEC and EIA source categories. The actual source is a corporate earnings release published by ExxonMobil. This manual registration does not exercise the secure acquisition sandbox. Do not commit downloaded documents, generated data or credentials.

## 5. Initialize the ontology

For a fresh installation without an active ontology, ask OpenClaw:

> Process the registered ExxonMobil Q1 2025 earnings release test excerpt, recover any tables requiring vision recovery, and generate an initial financial ontology using its source evidence. Validate the ontology and submit it for my approval.

Review the proposed ontology and explicitly approve it before proceeding. If an active financial ontology already exists, skip this step.

## 6. Run the autonomous update

Start a new OpenClaw conversation and enter:

> Run an autonomous knowledge graph update using only the newly added ExxonMobil Q1 2025 earnings release test excerpt.

OpenClaw coordinates document parsing, table recovery, entity extraction, relationship extraction, graph construction, validation and ontology gap investigation. Allow the workflow to complete. If an ontology extension requires approval, review and approve it before continuing.

## 7. Ask a financial question

> Compare ExxonMobil's upstream earnings across Q1 2024, Q4 2024 and Q1 2025. Break down the results by U.S. and non-U.S. operations and provide supporting source evidence using the knowledge graph.

This question uses comparative figures within the excerpt. Cross-document reasoning requires processing additional documents first.

## Demonstrated results

The original demonstration used an existing financial ontology (v1.2.0) and knowledge graph.

| Metric | Demonstrated result |
|---|---:|
| Document pages | 3 |
| Financial tables | 3 |
| Tables requiring vision recovery | 1 |
| New entities from the excerpt | 63 |
| Financial observations | 42 |
| New relationships | 193 |
| Fully connected new observations | 42/42 |
| Completed processing checkpoints | 3/3 |

[Watch the extended demonstration](https://youtu.be/fmbxHpn7ZYw).

## Limitations and reproduction notes

- The demonstrated run took more than 24 minutes. Runtime and extraction results vary by model, ontology and graph contents.
- The final table is truncated by the excerpt boundary. Missing values must not be inferred.
- Graph construction currently writes all eligible extracted records, not just those from the selected document. In the original run, 97 previously extracted nodes were also persisted; these were not part of the 63 new entities from the excerpt.
- The original graph-wide validation reported historical incomplete observations and isolated entities. All 42 observations from the test excerpt had their required subject, metric, period and source links.
- A fresh database does not contain the historical ontology or graph used in the recording. Initial ontology generation may produce different results.
- This walkthrough follows the demonstrated registration and processing approach but has not been independently tested end-to-end on a fresh clone. The source PDF link has not been independently rechecked.
