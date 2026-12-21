from __future__ import annotations

import os
import re
import json

from collections import defaultdict
from pathlib import Path

from backend.graph.connection import get_driver
from backend.ontology.manager import OntologyManager


class GraphBuilder:

    def __init__(self):
        self.ontology_manager = OntologyManager()
        self.database = os.environ["NEO4J_DATABASE"]

        self.extraction_root = Path("data/extraction")
        self.entities_path = (
            self.extraction_root / "entities.json"
        )
        self.relationships_path = (
            self.extraction_root / "relationships.json"
        )

    # --------------------------------------------------------
    # Helpers
    # --------------------------------------------------------

    @staticmethod
    def _load(path: Path) -> dict:
        if not path.exists():
            return {}

        return json.loads(
            path.read_text(encoding="utf-8")
        )

    @staticmethod
    def _safe_identifier(value: str) -> str:
        if not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*", value
        ):
            raise ValueError(
                f"Invalid Cypher identifier: {value}"
            )

        return value

    def _get_ontology(self):
        ontology = self.ontology_manager.get_active()

        if ontology is None:
            raise ValueError(
                "No active approved ontology."
            )

        return ontology

    @staticmethod
    def _prepare_properties(record: dict) -> dict:
        properties = {
            key: value
            for key, value in record["properties"].items()
            if value is not None
        }

        properties["ontology_version"] = (
            record["ontology_version"]
        )

        properties["evidence_refs"] = [
            json.dumps(
                item,
                sort_keys=True,
                ensure_ascii=False,
            )
            for item in record["evidence"]
        ]

        return properties

    # --------------------------------------------------------
    # Initialize Neo4j schema
    # --------------------------------------------------------

    def initialize_schema(self) -> dict:

        statements = [
            """
            CREATE CONSTRAINT graphclaw_entity_id
            IF NOT EXISTS
            FOR (n:GraphClawEntity)
            REQUIRE n.entity_id IS UNIQUE
            """,
            """
            CREATE INDEX graphclaw_entity_name
            IF NOT EXISTS
            FOR (n:GraphClawEntity)
            ON (n.name)
            """,
            """
            CREATE INDEX graphclaw_entity_type
            IF NOT EXISTS
            FOR (n:GraphClawEntity)
            ON (n.entity_type)
            """,
            """
            CREATE INDEX graphclaw_ontology_version
            IF NOT EXISTS
            FOR (n:GraphClawEntity)
            ON (n.ontology_version)
            """,
        ]

        with get_driver() as driver:
            for statement in statements:
                driver.execute_query(
                    statement,
                    database_=self.database,
                )

        return {
            "status": "schema_initialized",
            "constraints": 1,
            "indexes": 3,
        }

    # --------------------------------------------------------
    # Prepare entities
    # --------------------------------------------------------

    def _prepare_entities(
        self,
        entities: dict,
        ontology,
    ):
        definitions = {
            item.name: item
            for item in ontology.entity_types
        }

        groups = defaultdict(list)
        accepted = {}
        errors = []

        compatible_versions = set(
            self.ontology_manager.get_compatible_versions()
        )

        for entity_id, record in entities.items():
            try:
                entity_type = record["entity_type"]

                if entity_type not in definitions:
                    raise ValueError(
                        f"Unapproved entity type: {entity_type}"
                    )

                self._safe_identifier(entity_type)

                if record["entity_id"] != entity_id:
                    raise ValueError(
                        "Entity identifier mismatch."
                    )

                if (
                    record["ontology_version"]
                    not in compatible_versions
                ):
                    raise ValueError(
                        "Entity ontology version is incompatible."
                    )

                properties = self._prepare_properties(
                    record
                )

                properties.update({
                    "entity_id": entity_id,
                    "entity_type": entity_type,
                    "name": record["name"],
                    "graphclaw_managed": True,
                })

                groups[entity_type].append({
                    "entity_id": entity_id,
                    "properties": properties,
                })

                accepted[entity_id] = record

            except (ValueError, KeyError) as error:
                errors.append({
                    "entity_id": entity_id,
                    "error": str(error),
                })

        return groups, accepted, errors

    # --------------------------------------------------------
    # Prepare relationships
    # --------------------------------------------------------

    def _prepare_relationships(
        self,
        relationships: dict,
        entities: dict,
        ontology,
    ):
        definitions = {
            item.name: item
            for item in ontology.relationship_types
        }

        groups = defaultdict(list)
        errors = []

        compatible_versions = set(
            self.ontology_manager.get_compatible_versions()
        )

        for relationship_id, record in relationships.items():
            try:
                relationship_type = (
                    record["relationship_type"]
                )

                definition = definitions.get(
                    relationship_type
                )

                if definition is None:
                    raise ValueError(
                        "Unapproved relationship type."
                    )

                self._safe_identifier(
                    relationship_type
                )

                if (
                    record["relationship_id"]
                    != relationship_id
                ):
                    raise ValueError(
                        "Relationship identifier mismatch."
                    )

                if (
                    record["ontology_version"]
                    not in compatible_versions
                ):
                    raise ValueError(
                        "Relationship ontology version is incompatible."
                    )

                source_id = record["source_entity_id"]
                target_id = record["target_entity_id"]

                source = entities.get(source_id)
                target = entities.get(target_id)

                if source is None or target is None:
                    raise ValueError(
                        "Missing accepted endpoint entity."
                    )

                permitted = any(
                    constraint.source_entity_type
                    == source["entity_type"]
                    and constraint.target_entity_type
                    == target["entity_type"]
                    and (
                        source_id != target_id
                        or constraint.allow_self_relationship
                    )
                    for constraint in definition.constraints
                )

                if not permitted:
                    raise ValueError(
                        "Invalid relationship endpoints."
                    )

                properties = self._prepare_properties(
                    record
                )

                properties.update({
                    "relationship_id": relationship_id,
                    "graphclaw_managed": True,
                })

                groups[relationship_type].append({
                    "relationship_id": relationship_id,
                    "source_entity_id": source_id,
                    "target_entity_id": target_id,
                    "properties": properties,
                })

            except (ValueError, KeyError) as error:
                errors.append({
                    "relationship_id": relationship_id,
                    "error": str(error),
                })

        return groups, errors

    # --------------------------------------------------------
    # Write graph
    # --------------------------------------------------------

    @staticmethod
    def _write_graph(
        tx,
        entity_groups,
        relationship_groups,
    ):
        nodes_processed = 0
        nodes_created = 0
        relationships_processed = 0
        relationships_created = 0

        for entity_type, rows in entity_groups.items():

            query = f"""
            UNWIND $rows AS row

            MERGE (
                n:GraphClawEntity {{
                    entity_id: row.entity_id
                }}
            )

            SET n:{entity_type}
            SET n += row.properties

            RETURN count(n) AS processed
            """

            result = tx.run(query, rows=rows)
            record = result.single()

            nodes_processed += record["processed"]

            summary = result.consume()
            nodes_created += (
                summary.counters.nodes_created
            )

        for relationship_type, rows in (
            relationship_groups.items()
        ):

            query = f"""
            UNWIND $rows AS row

            MATCH (
                source:GraphClawEntity {{
                    entity_id: row.source_entity_id
                }}
            )

            MATCH (
                target:GraphClawEntity {{
                    entity_id: row.target_entity_id
                }}
            )

            MERGE (
                source
            )-[r:{relationship_type} {{
                relationship_id: row.relationship_id
            }}]->(
                target
            )

            SET r += row.properties

            RETURN count(r) AS processed
            """

            result = tx.run(query, rows=rows)
            record = result.single()

            relationships_processed += (
                record["processed"]
            )

            summary = result.consume()
            relationships_created += (
                summary.counters.relationships_created
            )

        return {
            "nodes_processed": nodes_processed,
            "nodes_created": nodes_created,
            "nodes_matched": (
                nodes_processed - nodes_created
            ),
            "relationships_processed": (
                relationships_processed
            ),
            "relationships_created": (
                relationships_created
            ),
            "relationships_matched": (
                relationships_processed
                - relationships_created
            ),
        }

    # --------------------------------------------------------
    # Build knowledge graph
    # --------------------------------------------------------

    def build_graph(self) -> dict:

        ontology = self._get_ontology()

        entities = self._load(self.entities_path)
        relationships = self._load(
            self.relationships_path
        )

        if not entities:
            return {
                "status": "no_entities",
                "message": (
                    "Entity extraction must be "
                    "completed first."
                ),
            }

        entity_groups, accepted, entity_errors = (
            self._prepare_entities(
                entities,
                ontology,
            )
        )

        relationship_groups, relationship_errors = (
            self._prepare_relationships(
                relationships,
                accepted,
                ontology,
            )
        )

        if entity_errors or relationship_errors:
            return {
                "status": "validation_failed",
                "entity_errors": entity_errors,
                "relationship_errors": relationship_errors,
                "message": (
                    "Resolve validation errors before "
                    "building the graph."
                ),
            }

        self.initialize_schema()

        with get_driver() as driver:
            with driver.session(
                database=self.database
            ) as session:

                result = session.execute_write(
                    self._write_graph,
                    entity_groups,
                    relationship_groups,
                )

        return {
            "status": "graph_built",
            "ontology_version": ontology.version,
            **result,
            "statistics": self.get_statistics(),
        }

    # --------------------------------------------------------
    # Graph statistics
    # --------------------------------------------------------

    def get_statistics(self) -> dict:

        with get_driver() as driver:

            nodes = driver.execute_query(
                """
                MATCH (n:GraphClawEntity)
                RETURN
                    n.entity_type AS entity_type,
                    count(n) AS total
                ORDER BY total DESC
                """,
                database_=self.database,
            )

            relationships = driver.execute_query(
                """
                MATCH
                    (:GraphClawEntity)
                    -[r]->
                    (:GraphClawEntity)
                WHERE r.graphclaw_managed = true
                RETURN
                    type(r) AS relationship_type,
                    count(r) AS total
                ORDER BY total DESC
                """,
                database_=self.database,
            )

        nodes_by_type = {
            record["entity_type"]: record["total"]
            for record in nodes.records
        }

        relationships_by_type = {
            record["relationship_type"]: record["total"]
            for record in relationships.records
        }

        ontology = self.ontology_manager.get_active()

        return {
            "active_ontology_version": (
                ontology.version if ontology else None
            ),
            "total_nodes": sum(
                nodes_by_type.values()
            ),
            "total_relationships": sum(
                relationships_by_type.values()
            ),
            "nodes_by_type": nodes_by_type,
            "relationships_by_type": (
                relationships_by_type
            ),
        }

    # --------------------------------------------------------
    # Basic graph validation
    # --------------------------------------------------------

    def validate_graph(self) -> dict:

        ontology = self._get_ontology()

        with get_driver() as driver:

            observations = driver.execute_query(
                """
                MATCH (o:GraphClawEntity:Observation)

                OPTIONAL MATCH
                    (subject:GraphClawEntity)
                    -[:HAS_OBSERVATION]->(o)

                WITH o, count(DISTINCT subject)
                    AS subjects

                OPTIONAL MATCH
                    (o)-[:MEASURES]->
                    (metric:GraphClawEntity:Metric)

                WITH o, subjects,
                    count(DISTINCT metric) AS metrics

                OPTIONAL MATCH
                    (o)-[:FOR_PERIOD]->
                    (period:GraphClawEntity:ReportingPeriod)

                WITH o, subjects, metrics,
                    count(DISTINCT period) AS periods

                OPTIONAL MATCH
                    (o)-[:REPORTED_IN]->
                    (document:GraphClawEntity:SourceDocument)

                WITH o, subjects, metrics, periods,
                    count(DISTINCT document) AS documents

                WHERE subjects <> 1
                    OR metrics <> 1
                    OR periods <> 1
                    OR documents <> 1

                RETURN
                    o.entity_id AS entity_id,
                    o.name AS name,
                    subjects,
                    metrics,
                    periods,
                    documents
                """,
                database_=self.database,
            )

            isolated = driver.execute_query(
                """
                MATCH (n:GraphClawEntity)
                WHERE NOT EXISTS {
                    MATCH (n)-[r]-(other:GraphClawEntity)
                    WHERE r.graphclaw_managed = true
                }
                RETURN count(n) AS total
                """,
                database_=self.database,
            )

            versions = driver.execute_query(
                """
                MATCH (n:GraphClawEntity)
                WHERE n.ontology_version IS NULL
                    OR NOT n.ontology_version IN $versions
                RETURN count(n) AS total
                """,
                parameters_={
                    "versions": (
                        self.ontology_manager
                        .get_compatible_versions()
                    )
                },
                database_=self.database,
            )

        incomplete = [
            dict(record)
            for record in observations.records
        ]

        statistics = self.get_statistics()

        mismatched_versions = (
            versions.records[0]["total"]
        )

        return {
            "status": (
                "empty_graph"
                if statistics["total_nodes"] == 0
                else "issues_found"
                if incomplete or mismatched_versions
                else "passed_basic_checks"
            ),
            "ontology_version": ontology.version,
            "incomplete_observation_count": len(
                incomplete
            ),
            "incomplete_observations": incomplete[:50],
            "isolated_entity_count": (
                isolated.records[0]["total"]
            ),
            "ontology_version_mismatches": (
                mismatched_versions
            ),
            "statistics": statistics,
        }
