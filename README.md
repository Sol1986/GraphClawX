# GraphClawX

### Autonomous Financial Intelligence Through Knowledge Graphs

Powered by OpenClaw, NVIDIA OpenShell and Neo4j.

GraphClawX is an AI-powered financial intelligence agent that transforms publicly available financial documents into a structured, interconnected knowledge graph.

Rather than relying on traditional document retrieval, GraphClawX identifies entities, extracts meaningful relationships and connects financial information across multiple sources, enabling evidence-backed financial reasoning.

OpenClaw serves as the central intelligence and orchestration layer, coordinating specialized skills, MCP tools, secure document acquisition, knowledge graph construction and human-governed ontology evolution.

## The Problem

Financial intelligence is fragmented across regulatory filings, market reports, financial statements and economic forecasts.

Traditional document-based AI systems can retrieve relevant passages but often struggle to establish meaningful connections between organizations, commodities, financial metrics, infrastructure and market risks across multiple documents.

GraphClawXX addresses this problem by transforming unstructured financial information into an interconnected, queryable knowledge graph with traceable source evidence.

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
| Telegram integration | Interact with GraphClawXX remotely and receive automation notifications. |
| Scheduled updates | Configure recurring financial document discovery and knowledge graph updates. |

## System Architecture

```mermaid
flowchart TD
    U[Telegram User] <--> OC[OpenClaw Agent]
    S[Weekly Scheduler] --> OC

    OC --> SK[Seven Specialized Skills]
    OC --> OS[NVIDIA OpenShell Agent Sandbox]

    SK --> MCP[GraphClawXX MCP Server]
    SK --> AP[Ontology Approval MCP Server]

    MCP --> AC[OpenShell Acquisition Sandbox]
    AC --> EIA[EIA Financial Reports]
    AC --> SEC[SEC EDGAR Filings]

    AC --> VT[Verified Document Transfer]
    VT --> DS[Local Document Storage]

    MCP --> DP[Document Processing]
    DS --> DP

    DP --> EX[Entity and Relationship Extraction]
    MCP --> OM[Ontology Management]
    AP --> OM
    OM --> EX

    EX --> GV[Graph Construction and Validation]
    GV --> N4J[(Neo4j Knowledge Graph)]

    MCP <--> N4J
    N4J <--> API[FastAPI Backend]
    API <--> UI[React Graph Dashboard]
```

## OpenClaw Integration

OpenClaw is the central intelligence layer responsible for orchestrating GraphClawXX's financial intelligence workflows.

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

GraphClawXX exposes 44 MCP tools across two servers:

- GraphClawXX MCP Server: 42 operational tools.
- Ontology Approval MCP Server: 2 approval and rejection tools.

This separation supports a human-governed ontology management workflow.

## NVIDIA OpenShell Integration

GraphClawXX uses NVIDIA OpenShell at two distinct execution boundaries.

### Agent Execution Sandbox

OpenClaw's native OpenShell sandbox backend isolates agent shell execution from the host environment.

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

## Knowledge Graph

The demonstration knowledge graph focuses on energy markets and publicly traded energy companies.

### Current Demonstration Dataset

| Metric | Value |
|---|---:|
| Graph nodes | 141 |
| Graph relationships | 362 |
| Entity types | 14 |
| Relationship types | 25 |
| Acquired documents | 9 |
| Indexed documents | 3 |
| Fully connected observations | 48 |
| Active ontology version | 1.0.0 |

The indexed demonstration documents include:

- Chevron Q3 2026 Form 10-Q.
- ExxonMobil 2025 Form 10-K.
- November 2026 EIA Short-Term Energy Outlook.

The knowledge graph connects financial entities and observations while preserving supporting document references.

### Example Financial Questions

- How are Chevron and ExxonMobil connected to the Caspian Pipeline Consortium?
- What infrastructure risks could affect multiple energy companies?
- How could changes in Brent crude oil prices affect energy producers?
- How do financial metrics differ between companies and reporting periods?
- What relationships exist between energy market forecasts, commodities and corporate operations?

## Human-Governed Ontology Evolution

Financial documents may introduce concepts or relationships that are not represented by the active ontology.

GraphClawXX is designed to:

1. Identify unsupported entities or relationships.
2. Record the underlying source evidence.
3. Continue processing ontology-compliant information.
4. Investigate whether an ontology extension is justified.
5. Generate and validate an additive ontology proposal.
6. Submit the proposal for human review.
7. Activate the new ontology version following explicit approval.
8. Reprocess affected information using the updated ontology.

Ontology versions and proposals are persisted to support traceability and backward compatibility.

Autonomous approval is prohibited by agent instructions. Independent backend enforcement of human authorization remains future work.

## Interactive Dashboard

GraphClawXX provides a React-based dashboard for exploring its financial knowledge graph.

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

GraphClawXX can be accessed through a private Telegram bot.

Users can ask financial questions, retrieve knowledge graph statistics and interact with the agent remotely.

Telegram also supports scheduled execution notifications and failure alerts.

## Autonomous Updates

GraphClawXX includes a configurable weekly automation designed to discover newly published or revised financial documents.

The workflow uses persistent checkpoints, document deduplication and the active approved ontology.

The configured schedule runs every Sunday at midnight in the America/Toronto time zone.

The schedule is currently disabled to control model usage during development and demonstration.

## Technology Stack

| Layer | Technology |
|---|---|
| Agent orchestration | OpenClaw |
| Agent security | NVIDIA OpenShell |
| Tool integration | FastMCP |
| Knowledge graph | Neo4j AuraDB |
| Backend | Python 3.12+ |
| Document parsing | Docling, PyMuPDF, pdfplumber |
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
GraphClawXX/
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

Configure the GraphClawXX `openclaw/` directory as the agent workspace.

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
| GraphClawXX | backend.mcp_server.server |
| GraphClawXX_approval | backend.mcp_server.approval_server |

Use the repository's `.venv/bin/python` executable and repository root as the working directory.

Restart the OpenClaw gateway after configuration:

```bash
openclaw gateway restart
openclaw mcp status
```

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
| Backend automated tests | 52 passed |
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

## Current Limitations

GraphClawXX is a functional hackathon prototype rather than a production financial intelligence platform.

- The complete autonomous update cycle for a newly discovered document has not been validated end to end.
- Autonomous ontology evolution and targeted reprocessing following approval require further integration testing.
- Human approval restrictions are instruction-based rather than independently enforced at the MCP backend.
- Scheduled tool permission hardening remains future work.
- Some complex financial tables require recovery or manual investigation.
- Fresh-machine installation has not been independently validated.
- The populated knowledge graph, financial documents, local registry and generated ontology artifacts are not included in the repository.
- Weekly automation is configured but disabled to control model consumption.

## Future Development

- Complete end-to-end autonomous update validation.
- Expand financial document and company coverage.
- Strengthen human approval authorization.
- Improve complex financial table extraction.
- Add financial reasoning evaluation datasets.
- Introduce additional graph analytics and temporal reasoning.
- Improve installation reproducibility.

## Hackathon Demonstration

GraphClawXX demonstrates how OpenClaw can operate as a specialized financial intelligence agent, combining autonomous workflows, secure execution, structured knowledge representation and evidence-backed reasoning.

Demo video: Coming soon.

## Disclaimer

GraphClawXX is an experimental financial research and knowledge graph application. It is not intended to provide investment advice or replace professional financial analysis.

Built for the OpenClaw Hackathon.