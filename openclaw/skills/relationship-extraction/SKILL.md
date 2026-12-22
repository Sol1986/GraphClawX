---
name: relationship-extraction
description: Discover and persist evidence-backed relationships between existing GraphClawX entities using the active approved ontology.
---

# GraphClawX Relationship Extraction

## 1. Objective

Discover meaningful relationships between previously
extracted entities using the active approved ontology
and financial source documents.

OpenClaw is responsible for interpreting documents,
understanding connections, and identifying supported
relationships.

Python is responsible for validation, deterministic
identifiers, deduplication, and storage.

Do not invent relationships or entity identifiers.

## 2. Available tools

### Ontology

- MCP.graphclaw.getActiveOntology
- MCP.graphclaw.getOntologyStatus

### Document discovery and reading

- MCP.graphclaw.listOntologyDocuments
- MCP.graphclaw.getDocumentInventory
- MCP.graphclaw.listDocumentSections
- MCP.graphclaw.readDocumentSection
- MCP.graphclaw.listDocumentTables
- MCP.graphclaw.readDocumentTable
- MCP.graphclaw.getDocumentTextBlock

### Knowledge extraction

- MCP.graphclaw.getExtractedEntities
- MCP.graphclaw.saveExtractedRelationships
- MCP.graphclaw.getExtractionStatistics

Use the actual tool schemas exposed by MCP.

Follow the GraphClawX operating rules in AGENTS.md.

## 3. Preconditions

Before extracting relationships:

1. Call MCP.graphclaw.getActiveOntology with
   mode="summary".
2. Confirm that an approved active ontology exists
   and record its version.
3. Retrieve extraction statistics.
4. Confirm that extracted entities exist.
5. Identify the requested source documents.
6. Identify relevant relationship types from the
   ontology summary.
7. Retrieve each required relationship definition
   using mode="filtered" and relationship_types
   containing one exact relationship type name.
8. Review the complete relationship definition
   before extracting relationships of that type.
9. Prioritize the requested document scope and
   available competency questions.

Never guess relationship properties, endpoint
types, direction or cardinality constraints.

If a required definition cannot be retrieved,
stop the affected extraction and report the issue.

If no approved ontology exists, stop.

If no extracted entities exist, report that entity
extraction must be completed first.

Do not automatically initiate entity extraction
unless explicitly authorized by the operator or
an approved orchestration workflow.

## 4. Understand the relationship schema

For each approved relationship type, understand:

- Relationship name and meaning
- Permitted source entity types
- Permitted target entity types
- Relationship direction
- Required properties
- Optional properties
- Cardinality constraints
- Self-relationship restrictions
- Extraction guidance

Never create a relationship type that is not
defined in the active ontology.

Do not reverse relationship direction merely
because the reverse direction reads naturally.

## 5. Retrieve existing entities

Use getExtractedEntities to retrieve entities.

Filter by entity type or document identifier
when possible.

Use pagination to retrieve additional entities
only when necessary.

Reuse the canonical entity identifiers returned
by the extraction service.

Do not generate identifiers yourself.

Use entity properties and identity attributes
to distinguish similarly named entities.

Entities from different documents may be connected
when the source evidence supports the connection.

## 6. Discover relationships

Explore relevant document sections and validated
tables to identify supported relationships.

Prioritize connections needed to answer the
competency questions in the approved ontology.

For every relationship:

- Select an approved relationship type.
- Identify the correct source entity.
- Identify the correct target entity.
- Confirm that the endpoint types are permitted.
- Confirm the correct relationship direction.
- Populate required relationship properties.
- Populate supported optional properties.
- Attach exact supporting source evidence.

Do not infer a relationship merely because two
entities appear in the same paragraph or table.

Distinguish documented relationships from
hypothetical or conditional relationships.

Preserve the assertion status required by
the approved ontology.

Do not convert possible effects into established
causal relationships.

## 7. Financial observations

When connecting financial observations, preserve
the measurement context defined by the ontology.

Verify that the observation is connected to the
correct measured subject, metric, reporting
period, and source document.

Connect additional dimensions when supported
and permitted by the ontology.

These may include:

- Geography
- Commodity
- Forecast scenario
- Price benchmark

Ensure scalar identity and dimension properties
agree with the corresponding relationship targets.

Do not connect observations to incompatible
metrics, reporting periods, or scenarios.

Do not treat a forecast as an actual result.

Do not create multiple incompatible subjects,
metrics, or periods for the same observation.

## 8. Relationship identity

Follow the relationship identity guidance in
the approved ontology.

Use consistent relationship_key values when
that property is required.

Preserve source-specific assertions, occurrence
locators, temporal context, and other applicable
identity dimensions.

Do not use changing financial values as identity
attributes unless explicitly required by the
approved ontology.

Repeated extraction of the same assertion should
reuse the same relationship identity properties.

Do not collapse separate source assertions
merely because their endpoints are identical.

## 9. Evidence requirements

Every relationship must have supporting evidence.

Evidence must contain:

- document_id
- content_hash
- block_id or table_id
- page_number when available
- Exact source excerpt
- Supported properties

For table cell evidence, include zero-based
row_index and column_index.

For table titles, captions, and footnotes,
omit cell coordinates.

Use multiple evidence records when necessary
to establish the relationship and its context.

Evidence must support the connection itself,
not merely the existence of its endpoints.

Use only evidence from the submitted document
revision.

Do not use uncertain or unavailable table cells.

Do not paraphrase or fabricate evidence excerpts.

Do not manually populate evidence_refs.
Python generates it from the submitted evidence.

## 10. Submit relationships

Use MCP.graphclaw.saveExtractedRelationships.

The submission structure is:

{
  "submission": {
    "document_id": "<document identifier>",
    "content_hash": "<document revision hash>",
    "ontology_version": "<active ontology version>",
    "relationships": [
      {
        "relationship_type": "<approved relationship>",
        "source_entity_id": "<existing canonical ID>",
        "target_entity_id": "<existing canonical ID>",
        "properties": {
          "<approved property>": "<supported value>"
        },
        "evidence": [
          {
            "document_id": "<document identifier>",
            "content_hash": "<document revision hash>",
            "block_id": "<source text block>",
            "page_number": null,
            "excerpt": "<exact source excerpt>",
            "supported_properties": [
              "<supported property>"
            ]
          }
        ]
      }
    ],
    "ontology_gaps": []
  }
}

This is a structural example only.

Use actual relationship definitions, properties,
entity identifiers, and source evidence.

Submit approximately 5 to 15 relationships
per invocation.

Submit sequentially, not in parallel.

Each submission must refer to one document revision.

## 11. Review validation results

After each submission, review:

- Accepted relationships
- Created relationships
- Merged relationships
- Skipped relationships
- Validation errors
- Saved ontology gaps

Correct supported mistakes and resubmit only
the affected relationships.

Do not repeatedly submit unchanged rejected
relationships.

Do not bypass backend validation.

If a required endpoint entity is missing,
report the missing entity.

Do not fabricate an endpoint or use an
unrelated entity as a substitute.

## 12. Identify ontology gaps

Record meaningful relationships that cannot
be represented by the approved ontology.

Possible gaps include:

- Missing relationship types
- Missing permitted endpoint combinations
- Missing relationship properties
- Inadequate relationship identity rules

Use the ontology_gaps field with:

- description
- suggested_change
- Supporting evidence

Do not treat missing extracted entities as
ontology gaps unless the ontology itself
cannot represent those entities.

Do not automatically modify the ontology.

Ontology evolution requires a separate
proposal and explicit operator approval.

## 13. Token-efficient execution

Process one document at a time.

Retrieve the active ontology summary once per execution.

Retrieve complete relationship definitions individually
using filtered mode as needed.

Reuse retrieved definitions while the active ontology
version remains unchanged.

Do not retrieve the complete ontology during routine
relationship extraction.

Reuse previously retrieved entity identifiers
and source evidence within the current session.

Avoid repeatedly reading identical sections
or tables without a specific reason.

Use filtered and paginated entity retrieval.

Prioritize relationships needed for the
requested competency questions.

Do not exhaustively evaluate every possible
pair of entities.

Persist relationships incrementally so
completed work is retained.

Do not repeatedly extract already completed
assertions without a reason.

## 14. Completion report

Retrieve extraction statistics after completing
the requested scope.

Report:

- Documents inspected
- Total persisted entities
- Total persisted relationships
- Relationship counts by type
- Created, merged, and skipped relationships
- Missing endpoint entities
- Important ontology gaps
- Coverage limitations
- Competency questions intended to be supported

Distinguish actual persisted results from
anticipated graph reasoning capabilities.

Do not claim that competency questions have
been answered until the graph has been
constructed and queried.

## 15. Boundaries

Relationship extraction does not authorize:

- Ontology modification or approval
- Unapproved entity extraction
- Neo4j graph construction
- Destructive file or database operations
- Access to unrelated private documents

Use only authorized GraphClawX tools.

Stop after completing the requested relationship
extraction and reporting the results.
