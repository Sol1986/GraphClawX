from unittest.mock import Mock

import pytest

from backend.ontology.manager import (
    OntologyManager,
    OntologyManagerError,
)
from backend.ontology.models import (
    OntologyDefinition,
    OntologyEvidence,
    OntologyChange,
    OntologyStatus,
    RelationshipTypeDefinition,
)


@pytest.fixture
def evidence():
    return OntologyEvidence(
        document_id="a" * 64,
        content_hash="b" * 64,
        block_id="text-000001",
        excerpt="Company A succeeded Company B.",
        justification="Supports successor relationship.",
    )


@pytest.fixture
def active(evidence):
    return OntologyDefinition(
        name="Financial Ontology",
        version="1.1.0",
        domain="Finance",
        description="Financial knowledge graph",
        scope="Corporate relationships",
        status="approved",
        approval={"approved_by": "Test"},
        source_documents=[{
            "document_id": "a" * 64,
            "content_hash": "b" * 64,
            "title": "Test Filing",
            "source": "SEC",
        }],
        entity_types=[{
            "name": "Organization",
            "description": "A company",
            "properties": [{
                "name": "name",
                "description": "Company name",
                "data_type": "string",
                "required": True,
            }],
            "identity_rules": [{
                "key_properties": ["name"],
                "description": "Company name",
            }],
            "extraction_guidance": "Extract companies.",
            "evidence": [evidence],
        }],
        relationship_types=[{
            "name": "RELATED_TO",
            "description": "Related organizations",
            "constraints": [{
                "source_entity_type": "Organization",
                "target_entity_type": "Organization",
            }],
            "extraction_guidance": "Extract relationships.",
            "evidence": [evidence],
        }],
        competency_questions=[{
            "question": "Which companies are related?",
            "description": "Find related companies.",
            "reasoning_type": "direct_lookup",
        }],
    )


@pytest.fixture
def manager(active):
    storage = Mock()
    storage.get_active.return_value = active

    return OntologyManager(
        storage=storage,
        validator=Mock(),
    )


@pytest.fixture
def extension(evidence):
    relationship = RelationshipTypeDefinition(
        name="SUCCESSOR_REGISTRANT_OF",
        description="Successor registrant relationship",
        constraints=[{
            "source_entity_type": "Organization",
            "target_entity_type": "Organization",
            "cardinality": "many_to_one",
        }],
        extraction_guidance="Extract explicit succession.",
        evidence=[evidence],
    )

    change = OntologyChange(
        change_type="add_relationship_type",
        target=relationship.name,
        description="Add successor registrant relationship.",
        reason="Existing relationships cannot represent it.",
        evidence=[evidence],
    )

    return {
        "base_version": "1.1.0",
        "new_version": "1.2.0",
        "relationship_types": [relationship],
        "changes": [change],
    }


def test_build_extension(manager, extension):
    proposal = manager.build_extension(**extension)

    assert proposal.version == "1.2.0"
    assert proposal.parent_version == "1.1.0"
    assert proposal.status == OntologyStatus.PROPOSED
    assert proposal.approval is None

    assert proposal.relationship_types[-1].name == (
        "SUCCESSOR_REGISTRANT_OF"
    )


def test_preserve_existing_definitions(
    manager, active, extension
):
    original = active.model_dump()

    proposal = manager.build_extension(**extension)

    assert proposal.entity_types == active.entity_types

    assert (
        proposal.relationship_types[:-1]
        == active.relationship_types
    )

    assert proposal.source_documents == active.source_documents
    assert proposal.competency_questions == active.competency_questions

    assert active.model_dump() == original


def test_reject_duplicate_relationship(
    manager, extension
):
    extension["relationship_types"][0].name = "RELATED_TO"
    extension["changes"][0].target = "RELATED_TO"

    with pytest.raises(
        OntologyManagerError,
        match="Relationship type already exists",
    ):
        manager.build_extension(**extension)


def test_reject_stale_base_version(manager, extension):
    extension["base_version"] = "1.0.0"

    with pytest.raises(OntologyManagerError):
        manager.build_extension(**extension)


def test_build_does_not_save_or_activate(
    manager, extension
):
    manager.build_extension(**extension)

    manager.storage.save_proposal.assert_not_called()
    manager.storage.save_approved.assert_not_called()
    manager.storage.set_active.assert_not_called()