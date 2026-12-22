# GraphClawX

### Autonomous Financial Intelligence Through Knowledge Graphs

Powered by OpenClaw, NVIDIA OpenShell and Neo4j.

GraphClawX is an AI-powered financial intelligence agent that transforms publicly available financial documents into a structured, interconnected knowledge graph.

Rather than relying on traditional document retrieval, GraphClawX identifies entities, extracts meaningful relationships and connects financial information across multiple sources, enabling evidence-backed financial reasoning.

OpenClaw serves as the central intelligence and orchestration layer, coordinating specialized skills, MCP tools, secure document acquisition, knowledge graph construction and human-governed ontology evolution.

## The Problem

Financial intelligence is fragmented across regulatory filings, market reports, financial statements and economic forecasts.

Traditional document-based AI systems can retrieve relevant passages but often struggle to establish meaningful connections between organizations, commodities, financial metrics, infrastructure and market risks across multiple documents.

GraphClawX addresses this problem by transforming unstructured financial information into an interconnected, queryable knowledge graph with traceable source evidence.

## Key Capabilities

| Capability | Description |
|---|---|
| Financial document discovery | Automatically discover public financial reports from EIA and SEC EDGAR. |
| Secure acquisition | Download financial documents inside a dedicated NVIDIA OpenShell sandbox. |
| Document intelligence | Extract text, tables and structured financial information from PDF and HTML documents. |
| Ontology generation | Generate, validate and manage versioned financial knowledge graph schemas. |
| Entity extraction | Identify financial entities according to an approved ontology. |
| Relationship extraction | Establish meaningful connections between entities across documents. |
| Knowledge graph construction | Build and maintain a persistent Neo4j knowledge graph. |
| Financial reasoning | Answer complex financial questions using graph relationships and source evidence. |
| Ontology evolution | Identify knowledge representation gaps and propose additive schema extensions. |
| Interactive visualization | Explore entities, relationships, documents and ontology definitions through a web dashboard. |
| Telegram integration | Interact with GraphClawX remotely and receive automation notifications. |
| Scheduled updates | Configure recurring financial document discovery and knowledge graph updates. |

## System Architecture

```mermaid
flowchart TD
    U[Telegram User] <--> OC[OpenClaw Agent]
    S[Weekly Scheduler] --> OC

    OC --> SK[Seven Specialized Skills]
    OC --> OS[NVIDIA OpenShell Agent Sandbox]

    SK --> MCP[GraphClawX MCP Server]
    SK --> AP[Ontology Approval MCP Server]

    MCP --> AC[OpenShell Acquisition Sandbox]
    AC --> EIA[EIA Financial Reports]
    AC --> SEC[SEC EDGAR Filings]

    AC --> VT[Verified Document Transfer]
    VT --> DS[Local Document Storage]

    MCP --> DP[Document Processing]
    DS --> DP

    DP --> EX[Entity and Relationship Extraction]
    DP --> TR[Table Recovery Queue]
    TR --> OC
    OC --> VI[Native Vision in OpenShell]
    VI --> MCP
    MCP --> TR
    MCP --> OM[Ontology Management]
    AP --> OM
    OM --> EX

    EX --> GV[Graph Construction and Validation]
    GV --> N4J[(Neo4j Knowledge Graph)]
    EX --> GAP[Ontology Gap Evidence]
    GAP --> OM
    OM --> REVIEW[Human Review via Telegram]
    REVIEW --> AP

    MCP <--> N4J
    N4J <--> API[FastAPI Backend]
    API <--> UI[React Graph Dashboard]
```

## OpenClaw Integration

OpenClaw is the central intelligence layer responsible for orchestrating GraphClawX's financial intelligence workflows.

The agent uses seven specialized skills:

| Skill | Responsibility |
|---|---|
| autonomous-update | Coordinate document discovery, processing, extraction and graph updates. |
| ontology-generation | Generate and propose validated ontology definitions. |
| entity-extraction | Extract and classify financial entities. |
| relationship-extraction | Identify relationships between extracted entities. |
| graph-construction | Construct and validate the knowledge graph. |
| graph-reasoning | Answer financial questions using graph evidence. |
| table-recovery | Recover and validate financial table information. |

GraphClawX exposes 46 MCP tools across two servers:

- GraphClawX MCP Server: 44 operational tools.
- Ontology Approval MCP Server: 2 approval and rejection tools.

This separation supports a human-governed ontology management workflow. The operational server includes two dedicated read-only tools for ontology gap investigation and version compatibility:

| MCP tool | Purpose |
|---|---|
| `get_ontology_gaps` | Inspect recorded representation gaps and supporting evidence. |
| `get_compatible_ontology_versions` | Identify compatible ontology versions for incremental extraction and graph construction. |

Both tools must be included in the operational MCP server's tool filter and the sandbox tool allowlist. Their OpenClaw callable names are `MCP.graphclaw.getOntologyGaps` and `MCP.graphclaw.getCompatibleOntologyVersions`. Exposing existing tools does not increase the registered tool count.

### Bounded Ontology Retrieval

The existing `get_active_ontology` tool supports three retrieval modes:

| Mode | Purpose |
|---|---|
| `full` | Retrieve the complete ontology for administrative and compatibility purposes. |
| `summary` | Discover entity types, relationship types and relationship constraints. |
| `filtered` | Retrieve complete definitions for selected entity or relationship types. |

The agent retrieves a summary first and requests individual definitions as needed, reusing them while the active version remains unchanged. In a development measurement, summary retrieval reduced the serialized payload from 230,369 to 14,183 characters (93.8%). No additional MCP tools or permissions are required.

### Intelligent Financial Table Discovery

The existing `list_document_tables` MCP tool provides both column-header previews and representative financial row labels through `row_label_preview`.

This enables OpenClaw to identify relevant financial tables without retrieving their complete contents, improving discovery of income statements, balance sheets, segment earnings, production volumes, refinery throughput and other financial disclosures.

The enhancement was verified across all 59 detected tables in ExxonMobil's Q1 2025 Form 10-Q. It requires no additional MCP tools, model calls or sandbox permissions.

Detailed table contents remain accessible through bounded, paginated retrieval.

### Deterministic Observation Identity

OpenClaw extracts financial observations and their supporting context. Python generates the canonical `observation_key` from seven ordered components: subject, metric, reporting period, measurement context, source document ID, source content hash and occurrence locator.

The backend checks source consistency and constructs the key before property validation and entity identity resolution. Identical identity components resolve to the same entity identifier; numerical values are excluded from identity. This prevents duplicates caused by inconsistent serialization, but does not guarantee correct semantic interpretation of the identity components.

Fourteen regression tests cover key generation, missing components, source consistency, preservation of correctly formatted keys, repeated submissions and exclusion of numerical values from identity. Document and evidence verification are mocked in these tests.

## NVIDIA OpenShell Integration

GraphClawX uses NVIDIA OpenShell at two distinct execution boundaries.

### Agent Execution Sandbox

OpenClaw's native OpenShell sandbox backend isolates agent shell execution from the host environment.

#### Financial Table Recovery

Docling performs primary parsing, and backend validation identifies defective tables. PyMuPDF renders the original PDF page, which the backend stages in the mirrored OpenShell workspace. OpenClaw inspects the image using its native `view_image` tool and submits reconstructed data through MCP for validation. Uncertain cells must remain explicitly marked; unresolved tables are tracked rather than fabricated.

The table-recovery component supports OpenShell workspace configuration and workspace-relative recovery image paths. Image preparation and native vision inspection were demonstrated successfully after resolving a Docker-specific workspace compatibility issue. Structural validation does not independently guarantee numerical accuracy.

### Financial Acquisition Sandbox

A dedicated acquisition sandbox handles external financial document discovery and downloads.

Security controls include:

- Restricted network access to approved EIA and SEC domains.
- Non-root execution.
- Isolated acquisition dependencies.
- No Neo4j credentials inside the acquisition sandbox.
- SHA-256 document integrity verification.
- File size and content validation.
- Controlled transfer into host document storage.
- Automatic sandbox file cleanup after successful acquisition.

The MCP servers, document processing pipeline and Neo4j connectivity remain host-side. OpenShell is not presented as isolating the entire application.

### Dynamic SEC Company Identification

GraphClawX resolves current company identifiers (CIKs)
using the official SEC ticker registry rather than
relying exclusively on static company identifiers.

The acquisition pipeline supports:

- Dynamic ticker-to-CIK resolution.
- Preservation of historical company identifiers.
- Persistent CIK history within the acquisition sandbox.
- Filing discovery across current and historical CIKs.
- Duplicate filing elimination.
- Latest filing selection across reporting entities.
- SEC filing URLs constructed using the correct CIK.

This enables continued document discovery when companies
change their SEC reporting identities following corporate
restructuring or other organizational changes.

The implementation has passed automated regression tests and live discovery following ExxonMobil's SEC reporting entity change. Historical filing acquisition was also demonstrated with ExxonMobil's Q3 2025 Form 10-Q.

## Knowledge Graph

The demonstration knowledge graph focuses on energy markets and publicly traded energy companies.

### Demonstration Dataset

| Metric | Initial baseline | Verified demo snapshot |
|---|---:|---:|
| Graph nodes | 141 | 166 |
| Graph relationships | 362 | 484 |
| Entity types | 14 | 14 |
| Relationship types | 25 | 28 |
| Acquired documents | 9 | 10 |
| Indexed documents | 3 | 4 |
| Fully connected observations | 48 | 64 |
| Active ontology version | 1.0.0 | 1.1.0 |

These figures represent the verified demonstration snapshot before supplementary table recovery. Indexed documents may have partial table coverage.

The indexed demonstration documents include:

- Chevron Q3 2026 Form 10-Q.
- ExxonMobil 2025 Form 10-K.
- November 2026 EIA Short-Term Energy Outlook.
- December 2026 EIA Short-Term Energy Outlook (partially processed at the demonstrated snapshot).

The knowledge graph connects financial entities and observations while preserving supporting document references.

### Latest Verified Development Snapshot

| Metric | Initial baseline | Latest verified graph snapshot |
|---|---:|---:|
| Graph nodes | 141 | 360 |
| Graph relationships | 362 | 1,325 |
| Entity types | 14 | 14 |
| Relationship types | 25 | 29 |
| Active ontology version | 1.0.0 | 1.2.0 |

These figures represent a verified graph construction snapshot, not a claim of complete document coverage. Additional acquired or partially extracted records are excluded until successful graph construction.

### Example Financial Questions

- How are Chevron and ExxonMobil connected to the Caspian Pipeline Consortium?
- What infrastructure risks could affect multiple energy companies?
- How could changes in Brent crude oil prices affect energy producers?
- How do financial metrics differ between companies and reporting periods?
- What relationships exist between energy market forecasts, commodities and corporate operations?

## Human-Governed Ontology Evolution

Financial documents may introduce concepts or relationships that are not represented by the active ontology.

GraphClawX is designed to:

1. Identify unsupported entities or relationships.
2. Record the underlying source evidence.
3. Continue processing ontology-compliant information.
4. Investigate whether an ontology extension is justified.
5. Generate and validate an additive ontology proposal.
6. Submit the proposal for human review.
7. Activate the new ontology version following explicit approval.
8. Reprocess affected information using the updated ontology.

Ontology versions and proposals are persisted to support traceability and backward compatibility.

### Demonstrated Ontology Evolution

OpenClaw investigated four recorded gaps and proposed three additive relationship types. The fourth gap did not require a schema change. Validation confirmed 134 of 134 supporting evidence references, with no errors or warnings. Following explicit operator approval through Telegram, ontology version 1.1.0 became active.

| Relationship | Source entity type | Target entity type |
|---|---|---|
| `CONTRACTED_COMMODITY` | CommercialContract | Commodity |
| `PARTICIPATES_IN` | Organization | OperatingAsset |
| `HAS_OPERATING_PRESENCE_IN` | Organization | Geography |

Targeted extraction added 12 relationships to the existing graph, increasing the relationship count from 362 to 374 without adding nodes. Subsequent December report processing added 25 nodes and 110 relationships.

Autonomous approval is prohibited by agent instructions. Independent backend enforcement of human authorization remains future work.

### Compact Ontology Extensions

The existing proposal validation and submission tools accept compact extensions for new entity and relationship types. The agent submits new definitions, supporting evidence, source documents, competency questions and change records. The backend reconstructs the complete proposed ontology, preserves existing definitions and validates compatibility before human review. The active ontology remains unchanged until approval. Other schema changes may require a full proposal.

### Corporate Successor Relationship

During processing of ExxonMobil's Q3 2026 Form 10-Q, GraphClawX identified a corporate successor relationship that the existing ontology could not adequately represent.

| Relationship | Source entity type | Target entity type |
|---|---|---|
| `SUCCESSOR_REGISTRANT_OF` | Organization | Organization |

Proposal validation confirmed 132 of 132 supporting evidence references, with no errors or warnings. Following explicit human approval through Telegram, ontology version 1.2.0 became active.

Targeted extraction linked ExxonMobil Holdings Corporation to the historical Exxon Mobil Corporation SEC registrant, preserving the effective date and supporting regulatory evidence. The graph retained 360 nodes and increased from 1,324 to 1,325 relationships.

## Interactive Dashboard

GraphClawX provides a React-based dashboard for exploring its financial knowledge graph.

Dashboard capabilities include:

- Knowledge graph statistics.
- Interactive entity and relationship visualization.
- Entity search and filtering.
- Document-specific graph exploration.
- Source evidence inspection.
- Financial document processing status.
- Ontology exploration.
- Technical entity and relationship properties.

## Telegram Integration

GraphClawX can be accessed through a private Telegram bot.

Users can ask financial questions, retrieve knowledge graph statistics and interact with the agent remotely.

Telegram also supports scheduled execution notifications and failure alerts.

## Autonomous Updates

GraphClawX includes a configurable weekly automation designed to discover newly published or revised financial documents.

The workflow uses persistent checkpoints, document deduplication and the active approved ontology.

The configured schedule runs every Sunday at midnight in the America/Toronto time zone.

The schedule is currently disabled to control model usage during development and demonstration.

A one-shot scheduled demonstration successfully checked for new publications and delivered a Telegram report. The already registered December report was detected and no duplicate graph update was performed. Existing downloads were not refreshed for revision detection, and unresolved tables were not retried in that run. Full unattended ingestion of a new publication remains to be validated.

### Autonomous Execution and Extraction Coverage

The autonomous workflow is designed to coordinate discovery, acquisition, parsing, sequential entity extraction batches, relationship extraction, graph construction, validation and ontology gap investigation. Evidence-backed ontology proposals require human approval before activation and targeted reprocessing.

The intended execution contract requires relevant financial statements, operating results and material disclosures to be inspected within the requested scope. A successful batch is an intermediate result, not a completed stage. Supporting skills should return control to the parent workflow, and routine processing should not require repeated operator approval.

Accepted records and persistent checkpoints support recovery from interruptions. Incomplete stages must remain unfinished. These are skill-level execution requirements rather than deterministic workflow enforcement; the strengthened coverage and continuation instructions require further live validation.

## Technology Stack

| Layer | Technology |
|---|---|
| Agent orchestration | OpenClaw |
| Agent security | NVIDIA OpenShell |
| Tool integration | FastMCP |
| Knowledge graph | Neo4j AuraDB |
| Backend | Python 3.12+ |
| Document parsing | Docling, PyMuPDF |
| HTML processing | Beautiful Soup |
| Data validation | Pydantic |
| Document registry | SQLite |
| Backend API | FastAPI |
| Frontend | React, TypeScript, Vite |
| Graph visualization | Cytoscape.js |
| Messaging | Telegram |
| Container runtime | Docker |
| Dependency management | uv, npm |
| Testing | pytest |

## Repository Structure

```text
GraphClaw/
├── backend/
│   ├── acquisition/
│   ├── api/
│   ├── extraction/
│   ├── graph/
│   ├── mcp_server/
│   ├── ontology/
│   ├── parsing/
│   └── validation/
├── frontend/
├── openclaw/
│   ├── AGENTS.md
│   └── skills/
├── openshell/
│   └── acquisition/
│       ├── Dockerfile
│       ├── policy.yaml
│       ├── requirements.txt
│       └── setup.sh
├── tests/
├── .env.example
├── pyproject.toml
├── uv.lock
└── README.md
```

## Local Development

### Prerequisites

- Python 3.12 or newer.
- uv package manager.
- Node.js compatible with the frontend dependencies.
- Docker.
- OpenClaw.
- NVIDIA OpenShell.
- Neo4j AuraDB instance or compatible Neo4j deployment.
- Supported OpenClaw model provider.

The demonstrated development environment uses Ubuntu through WSL2, Docker Desktop, OpenClaw 2026.12.16 and OpenShell 0.1.12.

### 1. Install Backend Dependencies

From the repository root:

```bash
uv sync
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
```

Update `.env` with your Neo4j connection information and a valid SEC contact email.

Never commit the working `.env` file.

### 3. Verify Neo4j Connectivity

```bash
uv run python -m backend.graph.connection
```

### 4. Provision the Acquisition Sandbox

Start Docker and the OpenShell gateway, then run:

```bash
bash openshell/acquisition/setup.sh
```

Verify the sandbox:

```bash
openshell sandbox list
```

### 5. Configure OpenClaw

Configure the GraphClawX `openclaw/` directory as the agent workspace.

Install and configure the native OpenShell sandbox plugin:

```bash
openclaw plugins install @openclaw/openshell-sandbox
```

Configure the sandbox backend:

```bash
openclaw config set agents.defaults.sandbox.backend openshell
```

The demonstrated OpenShell plugin configuration uses mirror mode, the local OpenShell gateway, an Ubuntu 24.04 image and `/sandbox/agent` as the remote agent workspace.

Register the following local stdio MCP servers using your repository's absolute paths:

| Server | Python module |
|---|---|
| `graphclaw` | `backend.mcp_server.server` |
| `graphclaw_approval` | `backend.mcp_server.approval_server` |

Use the repository's `.venv/bin/python` executable and repository root as the working directory.

#### Sandbox and MCP Permissions

The demonstrated configuration uses the following settings. Merge these into the existing OpenClaw configuration rather than replacing it wholesale:

```json
{
  "agents": {
    "defaults": {
      "sandbox": {
        "backend": "openshell",
        "mode": "all",
        "scope": "agent",
        "workspaceAccess": "ro"
      }
    }
  },
  "tools": {
    "elevated": {"enabled": false},
    "fs": {"workspaceOnly": true}
  }
}
```

Configure the OpenShell plugin in mirror mode. The demonstrated runtime workspace is `/sandbox`, with the agent workspace mirrored at `/sandbox/agent`.

Configure explicit per-server MCP tool inclusion filters and sandbox permissions (`tools.sandbox.tools.alsoAllow`). Include `get_ontology_gaps` and `get_compatible_ontology_versions` in the operational server filter and permit their corresponding runtime callable names in the sandbox. Preserve the other required operational tools and keep approval capabilities separate. Inspect the actual registered callable names before configuring permissions. Do not use unrestricted tool access or enable elevated execution to resolve permission errors.

A sanitized OpenClaw configuration example is provided in
[examples/openclaw.config.example.json](examples/openclaw.config.example.json).

Replace `__GRAPHCLAW_ROOT__` with the absolute path to your
cloned repository. Merge the provided settings into your existing
OpenClaw configuration while preserving your own authentication,
model provider and channel settings.

Restart the OpenClaw Gateway and verify the MCP configuration:

    openclaw gateway restart
    openclaw mcp doctor
    openclaw mcp status

This is a partial, sanitized configuration example, not a complete deployable OpenClaw configuration. Model provider, gateway, plugin, MCP registration and Telegram settings must be configured for the local installation. Never publish credentials or authentication tokens.


### 6. Start the Backend API

```bash
uv run uvicorn backend.api.main:app \
  --host 127.0.0.1 \
  --port 8000 \
  --reload
```

### 7. Start the Frontend

In a separate terminal:

```bash
cd frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

Open:

```text
http://localhost:5173
```

### 8. Open the OpenClaw Dashboard

```bash
openclaw dashboard
```

Telegram integration can optionally be configured using:

```bash
openclaw channels add
```

Restrict Telegram access to authorized users.

## Testing and Validation

Run backend tests:

```bash
uv run pytest -q
```

Build the frontend:

```bash
cd frontend
npm run build
```

### Demonstrated Validation Results

| Validation | Result |
|---|---|
| Backend automated tests | 74 passed |
| Dynamic SEC CIK resolution | Passed |
| Historical CIK discovery | Passed |
| CIK history persistence | Passed |
| Cross-CIK latest filing selection | Passed |
| Updated acquisition sandbox deployment | Passed |
| Live discovery following SEC CIK change | Passed |
| Frontend production build | Passed |
| Neo4j connectivity | Passed |
| Knowledge graph construction | Passed |
| Cross-document financial reasoning | Passed |
| Interactive dashboard | Passed |
| OpenShell agent sandbox | Passed |
| OpenShell network restrictions | Passed |
| Secure EIA acquisition | Passed |
| Secure SEC acquisition | Passed |
| Document integrity verification | Passed |
| Duplicate document handling | Passed |
| Sandbox download cleanup | Passed |
| Telegram conversations | Passed |
| Scheduled Telegram notifications | Passed |
| Telegram failure alerts | Passed |
| Ontology gap investigation | Passed |
| Evidence-backed ontology proposal and validation | Passed |
| Human approval through Telegram | Demonstrated |
| Targeted extraction after ontology evolution | Passed |
| OpenShell table image preparation and native vision inspection | Passed |
| Bounded ontology retrieval | Passed in direct backend checks |
| Compact ontology extension | Passed |
| Existing ontology definition preservation | Passed |
| Ontology evolution to version 1.2.0 | Demonstrated |
| Observation identity regression tests | 14 passed |



## Current Limitations

GraphClawX is a functional hackathon prototype rather than a production financial intelligence platform.

- Acquisition, partial processing and incremental graph updates were demonstrated; a fully unattended scheduled ingestion of a new publication remains unverified.
- Ontology evolution and targeted reprocessing were demonstrated; broader regression and integration testing remain necessary.
- Human approval restrictions are instruction-based rather than independently enforced at the MCP backend.
- Scheduled tool permission hardening remains future work.
- Some complex financial tables require recovery or manual investigation. At the verified demo snapshot, seven December report tables remained unresolved. OpenShell image access was subsequently verified, but complete reconstruction and recovered-table graph enrichment are not claimed here.
- Scheduled discovery did not refresh existing downloads for revision detection or retry unresolved tables in the demonstrated run.
- Autonomous continuation and extraction coverage depend on agent instructions and judgment. Premature termination has been observed; runtime limits may also interrupt execution.
- Deterministic Observation identity does not independently validate the semantic correctness of metric, period or context interpretation.
- Fresh-machine installation has not been independently validated.
- The populated knowledge graph, financial documents, local registry and generated ontology artifacts are not included in the repository.
- Weekly automation is configured but disabled to control model consumption.

## Reproduce the Demonstration

The [GraphClawX Demonstration Walkthrough](docs/DEMO_WALKTHROUGH.md)
provides step-by-step instructions and ready-to-use OpenClaw prompts
for reproducing the hackathon demonstration.

The walkthrough covers:

- Secure financial document acquisition.
- Financial document parsing and table recovery.
- Evidence-backed ontology generation.
- Human approval and ontology activation.
- Entity and relationship extraction.
- Neo4j knowledge graph construction and validation.
- Ontology gap investigation and evolution.
- Targeted extraction using an evolved ontology.
- Incremental financial document processing.
- Cross-document financial reasoning.
- Optional scheduled updates and Telegram reporting.

GraphClawX builds its knowledge graph dynamically from public
financial documents. No prebuilt ontology, database export or
private financial dataset is required.

Generated ontologies and graph statistics may vary depending on
the selected model and available source documents.

## Future Development

- Validate complete unattended ingestion, revision detection and recovery retries.
- Expand financial document and company coverage.
- Strengthen human approval authorization.
- Improve complex financial table extraction.
- Add financial reasoning evaluation datasets.
- Introduce additional graph analytics and temporal reasoning.
- Introduce persistent section-level extraction coverage tracking and deterministic stage completion checks.
- Improve recovery and validation of long-running autonomous updates.
- Improve installation reproducibility.


## Disclaimer

GraphClawX is an experimental financial research and knowledge graph application. It is not intended to provide investment advice or replace professional financial analysis.
