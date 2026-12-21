import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()


def get_driver():
    """Create a connection to the Neo4j database."""

    return GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(
            os.environ["NEO4J_USERNAME"],
            os.environ["NEO4J_PASSWORD"],
        ),
    )


if __name__ == "__main__":
    with get_driver() as driver:
        driver.verify_connectivity()

        result = driver.execute_query(
            "RETURN 'GraphClaw is online!' AS status",
            database_=os.environ["NEO4J_DATABASE"],
        )

        print(result.records[0]["status"])
        print("Successfully connected to Neo4j AuraDB!")
