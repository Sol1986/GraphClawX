from __future__ import annotations

import os
import re
import json

from neo4j import Query, READ_ACCESS

from backend.graph.connection import get_driver
from backend.ontology.manager import OntologyManager


class GraphQueryService:

    def __init__(self):
        self.database = os.environ["NEO4J_DATABASE"]
        self.ontology_manager = OntologyManager()

        self.query_timeout = 30
        self.max_records = 50
        self.max_response_chars = 24000

    # --------------------------------------------------------
    # Common read execution
    # --------------------------------------------------------

    def _read(self, cypher, parameters=None, limit=50):

        limit = max(1, min(limit, self.max_records))

        rows = []
        truncated = False
        response_size = 0

        with get_driver() as driver:

            with driver.session(
                database=self.database,
                default_access_mode=READ_ACCESS,
            ) as session:

                result = session.run(
                    Query(
                        cypher,
                        timeout=self.query_timeout,
                    ),
                    parameters=parameters or {},
                )

                for record in result:

                    if len(rows) >= limit:
                        truncated = True
                        break

                    row = record.data()

                    row_size = len(
                        json.dumps(
                            row,
                            default=str,
                            ensure_ascii=False,
                        )
                    )

                    if (
                        response_size + row_size
                        > self.max_response_chars
                    ):
                        truncated = True
                        break

                    rows.append(row)
                    response_size += row_size

                result.consume()

        return {
            "record_count": len(rows),
            "truncated": truncated,
            "records": rows,
        }

    # --------------------------------------------------------
    # 1. Retrieve graph schema
    # --------------------------------------------------------

    def get_schema(
        self,
        entity_type: str | None = None,
    ) -> dict:

        ontology = self.ontology_manager.get_active()

        if ontology is None:
            return {
                "status": "no_active_ontology"
            }

        entities = []

        for entity in ontology.entity_types:

            if (
                entity_type
                and entity.name != entity_type
            ):
                continue

            entities.append({
                "name": entity.name,
                "description": entity.description,
                "properties": [
                    {
                        "name": prop.name,
                        "type": prop.data_type.value,
                        "required": prop.required,
                    }
                    for prop in entity.properties
                    if prop.name != "evidence_refs"
                ],
            })

        relationships = []

        for relationship in ontology.relationship_types:

            constraints = [
                {
                    "source": item.source_entity_type,
                    "target": item.target_entity_type,
                    "cardinality": item.cardinality.value,
                }
                for item in relationship.constraints
            ]

            if entity_type and not any(
                item["source"] == entity_type
                or item["target"] == entity_type
                for item in constraints
            ):
                continue

            relationships.append({
                "name": relationship.name,
                "description": relationship.description,
                "constraints": constraints,
                "properties": [
                    {
                        "name": prop.name,
                        "type": prop.data_type.value,
                        "required": prop.required,
                    }
                    for prop in relationship.properties
                    if prop.name != "evidence_refs"
                ],
            })

        return {
            "ontology_version": ontology.version,
            "common_node_label": "GraphClawEntity",
            "node_identifier": "entity_id",
            "relationship_identifier": "relationship_id",
            "entity_types": entities,
            "relationship_types": relationships,
        }

    # --------------------------------------------------------
    # 2. Find entities
    # --------------------------------------------------------

    def find_entities(
        self,
        search: str = "",
        entity_type: str | None = None,
        limit: int = 20,
    ) -> dict:

        limit = max(1, min(limit, self.max_records))

        cypher = """
        MATCH (n:GraphClawEntity)

        WHERE (
            $entity_type IS NULL
            OR n.entity_type = $entity_type
        )

        AND (
            $search = ''
            OR toLower(n.name)
                CONTAINS toLower($search)
        )

        RETURN
            n.entity_id AS entity_id,
            n.name AS name,
            n.entity_type AS entity_type

        ORDER BY n.name

        LIMIT $limit
        """

        return self._read(
            cypher,
            {
                "search": search.strip(),
                "entity_type": entity_type,
                "limit": limit,
            },
            limit=limit,
        )

    # --------------------------------------------------------
    # 3. Execute dynamic Cypher
    # --------------------------------------------------------

    @staticmethod
    def _check_query(cypher: str):

        query = cypher.strip()

        if not query:
            raise ValueError("Query cannot be empty.")

        if len(query) > 12000:
            raise ValueError("Query is too long.")

        if ";" in query:
            raise ValueError(
                "Submit one Cypher statement without "
                "a semicolon."
            )

        if not re.match(
            r"^(MATCH|OPTIONAL\s+MATCH|WITH|UNWIND)\b",
            query,
            flags=re.IGNORECASE,
        ):
            raise ValueError(
                "Only graph retrieval queries are allowed."
            )

        blocked = (
            r"\b("
            r"CREATE|MERGE|DELETE|DETACH|SET|REMOVE|"
            r"DROP|ALTER|GRANT|DENY|REVOKE|"
            r"CALL|LOAD|FOREACH|SHOW|TERMINATE|"
            r"START|STOP|USE|INSERT"
            r")\b"
        )

        if re.search(
            blocked,
            query,
            flags=re.IGNORECASE,
        ):
            raise ValueError(
                "Write, administrative, and procedure "
                "operations are not allowed."
            )

        if not re.search(
            r"\bRETURN\b",
            query,
            flags=re.IGNORECASE,
        ):
            raise ValueError(
                "Query must return results."
            )

    def query_graph(
        self,
        cypher: str,
        parameters: dict | None = None,
        limit: int = 50,
    ) -> dict:

        try:

            self._check_query(cypher)

            result = self._read(
                cypher,
                parameters,
                limit=limit,
            )

            return {
                "status": "success",
                **result,
            }

        except Exception as error:

            return {
                "status": "query_failed",
                "error": str(error),
            }

    # --------------------------------------------------------
    # 4. Retrieve source evidence
    # --------------------------------------------------------

    def get_evidence(
        self,
        entity_ids: list[str] | None = None,
        relationship_ids: list[str] | None = None,
        limit: int = 20,
    ) -> dict:

        entity_ids = entity_ids or []
        relationship_ids = relationship_ids or []

        limit = max(1, min(limit, self.max_records))

        if not entity_ids and not relationship_ids:
            return {
                "status": "no_identifiers_provided",
                "evidence": [],
            }

        evidence = []
        seen = set()
        truncated = False
        response_size = 0

        def collect(records, identifier_field):

            nonlocal truncated, response_size

            for record in records:

                identifier = record[identifier_field]

                for raw in record.get("evidence_refs", []):

                    item = json.loads(raw)

                    key = json.dumps(
                        item,
                        sort_keys=True,
                    )

                    if key in seen:
                        continue

                    entry = {
                        identifier_field: identifier,
                        **item,
                    }

                    entry_size = len(
                        json.dumps(
                            entry,
                            ensure_ascii=False,
                        )
                    )

                    if (
                        len(evidence) >= limit
                        or response_size + entry_size
                        > self.max_response_chars
                    ):
                        truncated = True
                        return

                    seen.add(key)
                    evidence.append(entry)
                    response_size += entry_size

        if entity_ids:

            result = self._read(
                """
                MATCH (n:GraphClawEntity)

                WHERE n.entity_id IN $ids

                RETURN
                    n.entity_id AS entity_id,
                    n.evidence_refs AS evidence_refs

                LIMIT 50
                """,
                {"ids": entity_ids[:50]},
            )

            collect(
                result["records"],
                "entity_id",
            )

            truncated = (
                truncated or result["truncated"]
            )

        if relationship_ids:

            result = self._read(
                """
                MATCH
                    (:GraphClawEntity)
                    -[r]->
                    (:GraphClawEntity)

                WHERE r.relationship_id IN $ids

                RETURN
                    r.relationship_id AS relationship_id,
                    r.evidence_refs AS evidence_refs

                LIMIT 50
                """,
                {"ids": relationship_ids[:50]},
            )

            collect(
                result["records"],
                "relationship_id",
            )

            truncated = (
                truncated or result["truncated"]
            )

        return {
            "status": "success",
            "evidence_count": len(evidence),
            "truncated": truncated,
            "evidence": evidence,
        }
