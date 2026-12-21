import json

from fastapi import FastAPI, HTTPException, Query

from backend.graph.builder import GraphBuilder
from backend.graph.query_service import GraphQueryService
from backend.ontology.manager import OntologyManager
from backend.extraction.service import ExtractionService
from backend.extraction.progress import ExtractionProgress


app = FastAPI(
    title="GraphClaw Dashboard API",
    description="Read-only financial knowledge graph API",
    version="1.0.0",
)


@app.get("/api/health")
def health():

    return {
        "status": "online",
        "application": "GraphClaw",
    }


@app.get("/api/statistics")
def statistics():

    return {
        "graph": GraphBuilder().get_statistics(),
        "extraction": ExtractionService().get_statistics(),
        "processing": ExtractionProgress().get_statistics(),
        "ontology": OntologyManager().get_status(),
    }


@app.get("/api/ontology")
def ontology():

    active = OntologyManager().get_active()

    if active is None:
        raise HTTPException(
            status_code=404,
            detail="No active ontology",
        )

    return active.model_dump(mode="json")


@app.get("/api/ontology/proposals")
def ontology_proposals():

    return {
        "proposals": (
            OntologyManager().list_proposals()
        )
    }


@app.get("/api/graph")
def graph(
    limit: int = Query(
        default=100,
        ge=1,
        le=500,
    ),
):

    from backend.graph.connection import get_driver
    import os

    database = os.getenv(
        "NEO4J_DATABASE",
        "neo4j",
    )

    with get_driver() as driver:

        nodes_result = driver.execute_query(
            """
            MATCH (n:GraphClawEntity)
            RETURN
                n.entity_id AS id,
                n.name AS label,
                n.entity_type AS entity_type,
                n.evidence_refs AS evidence_refs
            ORDER BY n.entity_type, n.name
            LIMIT $limit
            """,
            parameters_={"limit": limit},
            database_=database,
        )

        nodes = [
            dict(record)
            for record in nodes_result.records
        ]

        for node in nodes:
            document_ids = set()

            for raw in node.pop("evidence_refs", None) or []:
                try:
                    evidence = json.loads(raw)
                    document_id = evidence.get("document_id")

                    if document_id:
                        document_ids.add(document_id)

                except (ValueError, TypeError, AttributeError):
                    continue

            node["document_ids"] = sorted(document_ids)

        node_ids = [
            node["id"]
            for node in nodes
        ]

        edges_result = driver.execute_query(
            """
            MATCH
                (a:GraphClawEntity)
                -[r]->
                (b:GraphClawEntity)
            WHERE
                a.entity_id IN $node_ids
                AND b.entity_id IN $node_ids
                AND r.graphclaw_managed = true
            RETURN
                r.relationship_id AS id,
                a.entity_id AS source,
                b.entity_id AS target,
                type(r) AS label,
                r.source_document_id AS document_id
            LIMIT 2000
            """,
            parameters_={
                "node_ids": node_ids
            },
            database_=database,
        )

        edges = [
            dict(record)
            for record in edges_result.records
        ]

    return {
        "nodes": nodes,
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
    }


@app.get("/api/entities/{entity_id}")
def entity_details(entity_id: str):

    service = GraphQueryService()

    result = service.query_graph(
        cypher="""
        MATCH (n:GraphClawEntity {
            entity_id: $entity_id
        })
        RETURN properties(n) AS entity
        """,
        parameters={
            "entity_id": entity_id
        },
        limit=1,
    )

    if result.get("status") == "query_failed":
        raise HTTPException(
            status_code=500,
            detail="Graph query failed",
        )

    records = result.get("records", [])

    if not records:
        raise HTTPException(
            status_code=404,
            detail="Entity not found",
        )

    return records[0]


@app.get("/api/entities/{entity_id}/evidence")
def entity_evidence(entity_id: str):

    return GraphQueryService().get_evidence(
        entity_ids=[entity_id],
        limit=20,
    )

@app.get("/api/documents")
def documents():

    from backend.acquisition.registry import DocumentRegistry

    registry = DocumentRegistry()
    progress_service = ExtractionProgress()

    results = []

    for document in registry.list_documents():

        progress = {}

        if document.content_hash:
            try:
                progress = progress_service.get_progress(
                    document.document_id
                )
            except ValueError:
                pass

        results.append({
            "document_id": document.document_id,
            "title": document.title,
            "source": document.source.value,
            "document_type": document.document_type.value,
            "publication_date": document.publication_date,
            "source_url": str(document.source_url),
            "status": document.status.value,
            "entities_completed": progress.get(
                "entities_completed", False
            ),
            "relationships_completed": progress.get(
                "relationships_completed", False
            ),
            "graph_indexed": progress.get(
                "graph_indexed", False
            ),
        })

    return {
        "total": len(results),
        "documents": results,
    }
