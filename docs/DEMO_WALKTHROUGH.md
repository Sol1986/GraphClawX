# GraphClawX | Reproduction and demo walkthrough

This guide starts with a fresh installation and an empty, dedicated Neo4j database. It recreates the workflow, not a fixed graph snapshot. Model-generated schemas, extraction coverage and graph counts may differ from the recorded demonstration.

## 1. Prepare the environment

Follow the repository README for installation, `.env.example`, Neo4j connectivity, OpenShell acquisition setup, OpenClaw authentication and sandbox setup. Adapt `examples/openclaw.config.example.json` to your absolute checkout path and merge its relevant settings into your own OpenClaw configuration; do not replace authentication or channel settings. Use your own credentials and SEC contact address. Do not commit `.env`.

Use a fresh checkout and a dedicated empty database, not an existing production graph. Keep the OpenClaw gateway running for conversational tests. `openclaw mcp doctor` should report both `graphclaw` and `graphclaw_approval` as OK. The source registers 44 operational and 2 approval tools; actual agent exposure depends on configuration. The CLI `mcp probe` requires offline state ownership in the demonstrated OpenClaw version and is not required for this walkthrough.

Start the API and frontend as described in the README. Open the OpenClaw dashboard. All prompts below are intended for the GraphClawX agent, not the terminal, unless explicitly marked otherwise.

## 2. Acquire the baseline documents

| Source | Document | Scope |
|---|---|---|
| EIA | November 2026 Short-Term Energy Outlook | Baseline |
| SEC | Chevron (CVX) 10-Q, period ending 2026-09-30 | Baseline |
| SEC | Exxon Mobil (XOM) 10-K, period ending 2025-12-31 | Baseline |
| EIA | December 2026 Short-Term Energy Outlook | Incremental update, later |

Public sources: https://www.eia.gov/outlooks/steo/ and https://www.sec.gov/edgar/search/ . Use acquisition tools rather than manually placing documents in data directories.

**Prompt:**

> Discover and download the November 2026 EIA Short-Term Energy Outlook using November 1–30, 2026 as the publication window. Discover SEC filings for CVX and XOM as of November 30, 2026, selecting the Chevron 10-Q for September 30, 2026 and Exxon Mobil 10-K for December 31, 2025. Use the authorized acquisition tools. If needed, broaden SEC discovery using latest_only=false and a suitable filing-date range. Verify the titles, reporting periods, document IDs and source URLs. Other filings may be downloaded by discovery, but do not process them. Do not acquire the December EIA report yet.

**Expected:** Three intended baseline documents identified in the registry. SEC discovery may download additional forms. Do not substitute different reports silently.

## 3. Parse the baseline

**Prompt:**

> Process only the three baseline documents identified above. Extract text, tables and provenance. Follow the table-recovery skill for unresolved tables where feasible, finalize the documents appropriately, and report usable content and unresolved limitations. Do not generate an ontology or extract graph entities yet.

**Expected:** Extraction-ready content, with unavailable tables explicitly reported. Partial processing is acceptable when reliable content remains.

## 4. Generate and approve the initial ontology

**Prompt:**

> Use the ontology-generation skill to design the initial entity-based financial ontology v1.0.0 from the three baseline documents. Ground entity types, relationships, identity rules and competency questions in actual source evidence. Validate the complete proposal, submit it for human review, report its ID and limitations, and stop without approving it.

**Expected:** Valid proposal awaiting human approval. Review the definitions and evidence before proceeding.

**Separate operator message, only after review:**

> I explicitly approve ontology proposal <ACTUAL_PROPOSAL_ID>, version 1.0.0. Activate it and verify the active ontology.

Replace the placeholder with the actual proposal ID. Never approve a proposal that you have not reviewed. Approval in this prototype is conversational, not independently authenticated authorization.

## 5. Extract knowledge and build the graph

Send these prompts sequentially, waiting for each stage to finish:

> Use the entity-extraction skill to extract and validate entities and financial observations from the three baseline documents under the active ontology. Preserve source evidence, reporting periods, units and forecast status. Record meaningful ontology gaps and report persisted extraction statistics.

> Use the relationship-extraction skill to extract and validate evidence-backed relationships for the same three documents. Reuse canonical entity IDs, record unsupported relationships as ontology gaps, and report persisted results.

> Use the graph-construction skill to build the Neo4j graph from the validated extraction records. Verify persisted node and relationship counts, graph consistency and document processing checkpoints. Mark completed stages only where verified. Report limitations.

**Expected:** Nonempty validated graph visible in the frontend, with evidence-backed observations and relationships. Rebuilding unchanged extraction records should not introduce duplicates. The recorded baseline contained 141 nodes and 362 relationships under an ontology with 14 entity types and 25 relationship types; these are reference results, not required targets.

## 6. Demonstrate ontology evolution

**Prompt:**

> Investigate recorded ontology gaps from the baseline documents. Determine whether the active ontology already supports each concept. For genuine gaps, propose only evidence-backed additive changes, preserving existing identities and compatible definitions. Validate and submit the complete evolved ontology, explain its analytical benefits, and stop for human approval. Do not force changes if no genuine gap exists.

The recorded demonstration identified three additions: CONTRACTED_COMMODITY, PARTICIPATES_IN and HAS_OPERATING_PRESENCE_IN. These are examples, not mandatory changes. A different initial ontology may already support them.

After reviewing any actual proposal, explicitly approve its actual ID and version in a separate operator message. Then send:

> Verify the newly approved ontology and compatible versions. Use the autonomous-update skill to perform targeted extraction of newly representable knowledge from affected baseline documents, without repeating full historical extraction. Build and validate the graph and report newly added records and preserved historical knowledge.

**Expected:** Compatible evolution, verified activation and targeted graph updates. The recorded run added 12 relationships without adding nodes. If no genuine gap exists, report that result rather than fabricating one.

## 7. Incremental update

**Prompt:**

> Use the autonomous-update skill to discover the December 2026 EIA Short-Term Energy Outlook within December 1–21, 2026. Process only that report using the active approved ontology. Check persistent progress, parse and recover tables where feasible, extract validated entities and relationships, update Neo4j, and investigate any genuine ontology gaps. Leave any new proposal pending. Report before/after graph statistics and unresolved content.

**Expected:** New evidence added without deleting historical observations. The recorded run reached 166 nodes and 484 relationships, with seven unresolved tables at that point. These counts are illustrative, not acceptance thresholds.

## 8. Table recovery (optional)

> List unresolved table recoveries for the December 2026 EIA report. If table 4a on page 39 is pending, prepare its image, inspect it using the authorized image tool, and follow the table-recovery skill to reconstruct only readable content. Validate the submission, finalize the document as appropriate, then perform targeted extraction of newly recovered knowledge and update and validate the graph. Report each confirmed result separately.

The table identifier in the recorded run was `table-000275`; discover the actual identifier in your run. Image preparation and inspection do not establish successful reconstruction or graph insertion. The repository includes an OpenShell workspace compatibility fix for image staging.

## 9. Cross-document financial reasoning

> Using only the knowledge graph and its source evidence, compare the November and December EIA forecasts for Q4 2027 Brent crude prices. Explain how the forecast relates to Chevron and Exxon Mobil using documented commodity exposures or sensitivities. Show relevant graph paths, source documents, reporting periods, units and the distinction between facts, calculations and inference. Report missing knowledge rather than inventing it.

**Expected:** Read-only graph queries and traceable evidence across reports. The recorded example compared approximately $76.94 and $77 per barrel and discussed Chevron's disclosed sensitivity; verify actual extracted evidence rather than assuming those values are present.

## 10. Optional Telegram and scheduled updates

Configure your own Telegram channel using the OpenClaw channel setup in the README. Verify that the intended recipient can communicate with the agent. Never publish bot tokens or private chat identifiers.

Example one-shot test, run in the terminal after replacing the destination placeholder:

```bash
openclaw cron add --name "GraphClawX Demo Update" \
  --at 2m --session isolated --announce --channel telegram \
  --to YOUR_TELEGRAM_CHAT_ID --timeout-seconds 1800 \
  --message "Use the autonomous-update skill to check EIA reports published December 1–21, 2026. Check document progress and process only eligible unfinished or new documents in scope. Do not approve ontology changes. Report actual graph counts, changes, pending proposals and unresolved tables. Do not refresh existing downloads for this test."
```

For a recurring weekly schedule, replace `--at 2m` with `--cron '0 0 * * 0' --tz America/Toronto` and choose a rolling discovery scope in the message. For example, check the previous seven days of EIA and configured SEC sources, including unfinished work in that scope. Request `refresh_existing` explicitly if revision detection is desired. Keep schedules bounded, avoid overlapping manual runs, and disable test schedules when finished. Scheduled runs require the gateway and relevant services to remain available and may consume model credits.

## 11. Acceptance and limitations

- Both MCP servers configured and callable for the required workflows.
- Seven project skills available to the agent.
- Acquisition sandbox permits authorized EIA/SEC requests and denies unauthorized network access; the agent execution sandbox is separate. The host-side backend is not fully sandboxed.
- Initial ontology validated and explicitly approved before extraction.
- Graph records preserve source provenance; unchanged rebuilds do not duplicate records.
- Genuine ontology gaps produce pending proposals, not automatic activation.
- Incremental processing preserves historical observations and reports partial failures.
- Financial answers distinguish source evidence from inference.
- Optional scheduled reports reach the configured Telegram recipient.

Fresh-install execution of this guide has not been independently verified. Public documents may be revised, model output varies, parsing may leave unresolved tables, and the approval mechanism is instruction-based. The recorded run is evidence of the demonstrated workflows, not a guarantee of identical results on every installation.
