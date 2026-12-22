import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.extraction.models import EntitySubmission
from backend.extraction.service import ExtractionService


DOCUMENT_ID = "a" * 64
CONTENT_HASH = "b" * 64

IDENTITY_FIELDS = (
    "subject_key",
    "metric_key",
    "period_key",
    "context_key",
    "source_document_id",
    "source_content_hash",
    "occurrence_locator",
)


@pytest.fixture
def properties():
    return {
        "subject_key": "CIK:0000034088",
        "metric_key": '["revenue","flow"]',
        "period_key": '["duration","2026-01-01","2026-03-31"]',
        "context_key": '{"unit":"USD","scale_power":6}',
        "source_document_id": DOCUMENT_ID,
        "source_content_hash": CONTENT_HASH,
        "occurrence_locator": "table-000096:r4c2",
        "raw_value": "83,161",
        "decimal_value": "83161",
    }


@pytest.fixture
def service(tmp_path, properties):
    # Avoid initializing production storage and services.
    service = ExtractionService.__new__(ExtractionService)

    service.root = tmp_path
    service.entities_path = tmp_path / "entities.json"
    service.relationships_path = tmp_path / "relationships.json"
    service.gaps_path = tmp_path / "ontology_gaps.json"

    property_definitions = [
        SimpleNamespace(
            name=name,
            required=True,
            data_type=SimpleNamespace(value="string"),
            allowed_values=[],
        )
        for name in [*properties, "observation_key"]
    ]

    definition = SimpleNamespace(
        name="Observation",
        properties=property_definitions,
        identity_rules=[
            SimpleNamespace(
                key_properties=["observation_key"],
                case_sensitive=True,
            )
        ],
    )

    service._get_ontology = Mock(
        return_value=SimpleNamespace(
            version="1.2.0",
            entity_types=[definition],
        )
    )

    service._check_document = Mock()
    service._verify_evidence = Mock()

    return service


def make_submission(properties):
    return EntitySubmission(
        document_id=DOCUMENT_ID,
        content_hash=CONTENT_HASH,
        ontology_version="1.2.0",
        entities=[
            {
                "entity_type": "Observation",
                "name": "ExxonMobil Q1 2026 revenue",
                "properties": properties,
                "evidence": [
                    {
                        "document_id": DOCUMENT_ID,
                        "content_hash": CONTENT_HASH,
                        "table_id": "table-000096",
                        "row_index": 4,
                        "column_index": 2,
                        "excerpt": "83,161",
                        "supported_properties": [
                            "raw_value",
                            "decimal_value",
                        ],
                    }
                ],
            }
        ],
    )


def expected_key(properties):
    return json.dumps(
        [properties[field] for field in IDENTITY_FIELDS],
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def test_placeholder_key_is_replaced(service, properties):
    properties["observation_key"] = "PLACEHOLDER"

    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 1
    assert result["skipped"] == 0

    records = service._load(service.entities_path)
    record = next(iter(records.values()))

    assert record["properties"]["observation_key"] == (
        expected_key(properties)
    )


def test_missing_key_is_generated(service, properties):
    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 1

    records = service._load(service.entities_path)
    record = next(iter(records.values()))

    assert record["properties"]["observation_key"] == (
        expected_key(properties)
    )


@pytest.mark.parametrize("field", IDENTITY_FIELDS)
def test_missing_identity_component_rejected(
    service, properties, field
):
    del properties[field]

    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 0
    assert result["skipped"] == 1
    assert service._load(service.entities_path) == {}


def test_incorrect_source_document_rejected(
    service, properties
):
    properties["source_document_id"] = "c" * 64

    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 0
    assert result["skipped"] == 1
    assert "source document mismatch" in (
        result["errors"][0]["error"]
    )
    assert service._load(service.entities_path) == {}


def test_incorrect_source_hash_rejected(
    service, properties
):
    properties["source_content_hash"] = "c" * 64

    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 0
    assert result["skipped"] == 1
    assert "source content hash mismatch" in (
        result["errors"][0]["error"]
    )
    assert service._load(service.entities_path) == {}


def test_repeated_submission_does_not_duplicate(
    service, properties
):
    properties["observation_key"] = "PLACEHOLDER"

    first = service.save_entities(
        make_submission(properties)
    )

    properties["observation_key"] = expected_key(properties)

    second = service.save_entities(
        make_submission(properties)
    )

    assert first["accepted"] == 1
    assert second["accepted"] == 1

    assert first["entities"][0]["action"] == "created"
    assert second["entities"][0]["action"] == "merged"

    assert (
        first["entities"][0]["entity_id"]
        == second["entities"][0]["entity_id"]
    )

    records = service._load(service.entities_path)
    assert len(records) == 1


def test_correct_existing_key_is_preserved(
    service, properties
):
    original_key = expected_key(properties)
    properties["observation_key"] = original_key

    result = service.save_entities(
        make_submission(properties)
    )

    assert result["accepted"] == 1

    records = service._load(service.entities_path)
    record = next(iter(records.values()))

    assert record["properties"]["observation_key"] == original_key


def test_numerical_value_is_excluded_from_identity(
    service, properties
):
    first_key = service._build_observation_key(properties)

    properties["raw_value"] = "90,000"
    properties["decimal_value"] = "90000"

    second_key = service._build_observation_key(properties)

    assert first_key == second_key
