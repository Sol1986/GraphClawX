---
name: graph-construction
description: Construct and validate the Neo4j knowledge graph from previously extracted GraphClawX entities and relationships.
---

# GraphClawX Graph Construction

## 1. Objective

Construct or update the Neo4j knowledge graph using
previously extracted entities and relationships.

Use the active approved ontology.

Python handles all database writes, deterministic
identifiers, schema mapping, and evidence preservation.

Do not generate arbitrary Cypher write statements.

## 2. Available tools

- MCP.graphclaw.getOntologyStatus
- MCP.graphclaw.getExtractionStatistics
- MCP.graphclaw.buildKnowledgeGraph
- MCP.graphclaw.getGraphStatistics
- MCP.graphclaw.validateKnowledgeGraph

Use the actual tool schemas exposed by MCP.

Follow the operating rules in AGENTS.md.

## 3. Preconditions

Before constructing the graph:

1. Confirm that an approved ontology exists.
2. Retrieve extraction statistics.
3. Confirm that extracted entities exist.
4. Confirm that relationship extraction has been
   completed for the requested scope.
5. Retrieve existing graph statistics.

If entity or relationship extraction is incomplete,
report the missing prerequisite.

Do not automatically initiate extraction unless
authorized by the operator or an approved workflow.

Do not construct an empty graph.

## 4. Construct the graph

Invoke MCP.graphclaw.buildKnowledgeGraph.

The backend will:

- Read persisted extraction records.
- Validate ontology versions.
- Validate entity and relationship types.
- Validate relationship endpoints.
- Initialize required Neo4j constraints and indexes.
- Create or update nodes.
- Create or update relationships.
- Preserve source evidence.

Graph construction uses deterministic identifiers
and MERGE operations.

Repeated construction with unchanged extraction
records should not create duplicate graph records.

If construction returns validation_failed,
inspect and report the validation errors.

Do not bypass validation or modify extraction
files directly.

## 5. Validate the graph

After successful construction:

1. Invoke getGraphStatistics.
2. Invoke validateKnowledgeGraph.
3. Compare persisted graph counts against
   extraction statistics.
4. Review incomplete observations.
5. Review isolated entities.
6. Review ontology version mismatches.

Do not treat an empty graph as a successful build.

Do not treat basic validation as proof that every
financial assertion is semantically correct.

Isolated entities may be legitimate, but report
them as potential coverage limitations.

If validation identifies missing observation
relationships, report the affected entities.

Do not invent missing relationships.

## 6. Ontology evolution

Always use the currently approved ontology.

If existing extraction records use an older
ontology version, report the mismatch.

Do not relabel existing records or change their
ontology version merely to bypass validation.

Reconciliation with a newly approved ontology
must occur before rebuilding incompatible records.

## 7. Completion report

Report:

- Active ontology version
- Graph construction status
- Nodes created
- Existing nodes matched
- Relationships created
- Existing relationships matched
- Total persisted nodes
- Total persisted relationships
- Counts by entity type
- Counts by relationship type
- Graph validation status
- Incomplete observations
- Isolated entities
- Ontology version mismatches
- Important limitations

Distinguish actual database results from expected
knowledge graph capabilities.

Do not claim that competency questions have been
answered until the graph has been queried.

## 8. Boundaries

Graph construction does not authorize:

- Arbitrary Cypher write statements
- Deletion of existing nodes or relationships
- Database resets
- Ontology modification or approval
- Unauthorized extraction
- Access to unrelated databases

Use only authorized GraphClawX MCP tools.

Stop after graph construction, validation,
and reporting are complete.
