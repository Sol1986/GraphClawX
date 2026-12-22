
from __future__ import annotations

import argparse
import fcntl
import json

from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from backend.ontology.models import (
    OntologyDefinition,
    OntologyStatus,
    OntologyApproval,
    EntityTypeDefinition,
    RelationshipTypeDefinition,
    OntologySourceDocument,
    OntologyChange,
    CompetencyQuestion,
    ChangeType,
)

from backend.ontology.storage import (
    OntologyStorage,
)

from backend.ontology.validator import (
    OntologyValidator,
    OntologyValidationResult,
    OntologyValidationIssue,
    ValidationSeverity,
)


# ============================================================
# Exceptions
# ============================================================


class OntologyManagerError(Exception):
    pass


# ============================================================
# Ontology manager
# ============================================================


class OntologyManager:

    def __init__(
        self,
        storage: OntologyStorage | None = None,
        validator: OntologyValidator | None = None,
    ):

        self.storage = (
            storage or OntologyStorage()
        )

        self.validator = (
            validator or OntologyValidator()
        )

    # Implement ontology version compatibility
    def get_compatible_versions(self) -> list[str]:
        """
        Return the active ontology version and its
        approved additive ancestor versions.
        """

        ontology = self.get_active()

        if ontology is None:
            return []

        versions = []
        visited = set()

        while ontology is not None:

            if ontology.version in visited:
                raise ValueError(
                    "Circular ontology version history."
                )

            visited.add(ontology.version)
            versions.append(ontology.version)

            if ontology.parent_version is None:
                break

            if any(
                change.breaking_change
                or change.migration_required
                for change in ontology.changes
            ):
                break

            parent = self.storage.get_approved(
                ontology.parent_version
            )

            if parent is None:
                raise ValueError(
                    "Approved parent ontology not found."
                )

            if parent.version != ontology.parent_version:
                raise ValueError(
                    "Parent ontology version mismatch."
                )

            ontology = parent

        return versions


    # ========================================================
    # Lifecycle locking
    # ========================================================

    @contextmanager
    def _lifecycle_lock(self):

        lock_path = (
            self.storage.root / ".lifecycle.lock"
        )

        with lock_path.open("a+") as lock:

            fcntl.flock(
                lock.fileno(),
                fcntl.LOCK_EX,
            )

            try:

                yield

            finally:

                fcntl.flock(
                    lock.fileno(),
                    fcntl.LOCK_UN,
                )

    # ========================================================
    # Shared helpers
    # ========================================================

    @staticmethod
    def _now() -> datetime:

        return datetime.now(timezone.utc)

    @staticmethod
    def _version_tuple(
        version: str,
    ) -> tuple[int, ...]:

        return tuple(
            map(int, version.split("."))
        )

    @staticmethod
    def _summary(
        ontology: OntologyDefinition,
    ) -> dict:

        return {
            "ontology_id": ontology.ontology_id,
            "name": ontology.name,
            "version": ontology.version,
            "parent_version": ontology.parent_version,
            "domain": ontology.domain,
            "status": ontology.status.value,
            "entity_type_count": len(
                ontology.entity_types
            ),
            "relationship_type_count": len(
                ontology.relationship_types
            ),
            "competency_question_count": len(
                ontology.competency_questions
            ),
            "source_document_count": len(
                ontology.source_documents
            ),
            "change_count": len(
                ontology.changes
            ),
            "created_at": (
                ontology.created_at.isoformat()
            ),
        }

    # ========================================================
    # Schema discovery
    # ========================================================

    def get_schema(self) -> dict:

        return OntologyDefinition.model_json_schema()

    # ========================================================
    # Lifecycle validation
    # ========================================================

    def _validate_lifecycle(
        self,
        ontology: OntologyDefinition,
        result: OntologyValidationResult,
    ) -> OntologyValidationResult:

        issues = list(result.issues)

        def add_error(
            code: str,
            message: str,
            location: str,
        ):

            issues.append(
                OntologyValidationIssue(
                    code=code,
                    message=message,
                    location=location,
                    severity=ValidationSeverity.ERROR,
                )
            )

        active = self.storage.get_active()

        if ontology.status != OntologyStatus.PROPOSED:

            add_error(
                "INVALID_PROPOSAL_STATUS",
                "Ontology submissions must be proposed",
                "status",
            )

        if ontology.approval is not None:

            add_error(
                "UNAUTHORIZED_APPROVAL_METADATA",
                "Proposals cannot contain approval metadata",
                "approval",
            )

        # Initial ontology
        if active is None:

            if self.storage.list_approved():

                add_error(
                    "MISSING_ACTIVE_ONTOLOGY",
                    (
                        "Approved versions exist but no "
                        "active ontology is configured"
                    ),
                    "version",
                )

            if ontology.version != "1.0.0":

                add_error(
                    "INVALID_INITIAL_VERSION",
                    "Initial ontology must use version 1.0.0",
                    "version",
                )

            if ontology.parent_version is not None:

                add_error(
                    "UNEXPECTED_PARENT_VERSION",
                    "Initial ontology cannot have a parent",
                    "parent_version",
                )

        # Ontology evolution
        else:

            if ontology.parent_version != active.version:

                add_error(
                    "PARENT_VERSION_MISMATCH",
                    (
                        "Proposal must extend the currently "
                        f"active ontology {active.version}"
                    ),
                    "parent_version",
                )

            if (
                self._version_tuple(ontology.version)
                <= self._version_tuple(active.version)
            ):

                add_error(
                    "INVALID_VERSION_INCREMENT",
                    "New version must exceed active version",
                    "version",
                )

            if not ontology.changes:

                add_error(
                    "MISSING_CHANGE_HISTORY",
                    "Evolution requires documented changes",
                    "changes",
                )

            # Prevent unsupported destructive evolution.
            # Migration execution will be implemented later.

            if any(
                change.breaking_change
                or change.migration_required
                for change in ontology.changes
            ):

                add_error(
                    "MIGRATION_NOT_SUPPORTED",
                    (
                        "Breaking changes and migrations "
                        "require a separate migration workflow"
                    ),
                    "changes",
                )

            self._validate_additive_evolution(
                active,
                ontology,
                add_error,
            )

        approved_versions = {
            item.version
            for item in self.storage.list_approved()
        }

        if ontology.version in approved_versions:

            add_error(
                "VERSION_ALREADY_APPROVED",
                "This ontology version already exists",
                "version",
            )

        result.issues = issues

        result.error_count = sum(
            issue.severity == ValidationSeverity.ERROR
            for issue in issues
        )

        result.warning_count = sum(
            issue.severity == ValidationSeverity.WARNING
            for issue in issues
        )

        result.valid = result.error_count == 0

        return result

    # ========================================================
    # Additive evolution safeguards
    # ========================================================

    @staticmethod
    def _validate_additive_evolution(
        active: OntologyDefinition,
        proposed: OntologyDefinition,
        add_error,
    ) -> None:

        proposed_entities = {
            entity.name: entity
            for entity in proposed.entity_types
        }

        proposed_relationships = {
            relationship.name: relationship
            for relationship in proposed.relationship_types
        }

        def check_properties(
            old_properties,
            new_properties,
            location,
        ):

            new_map = {
                prop.name: prop
                for prop in new_properties
            }

            old_names = {
                prop.name
                for prop in old_properties
            }

            for old in old_properties:

                new = new_map.get(old.name)

                if new is None:

                    add_error(
                        "PROPERTY_REMOVED",
                        f"Property {old.name} was removed",
                        location,
                    )

                    continue

                if new.data_type != old.data_type:

                    add_error(
                        "PROPERTY_TYPE_CHANGED",
                        f"Data type changed for {old.name}",
                        location,
                    )

                if new.required and not old.required:

                    add_error(
                        "PROPERTY_REQUIREMENT_CHANGED",
                        (
                            f"Optional property {old.name} "
                            "became required"
                        ),
                        location,
                    )

                if new.unit != old.unit:

                    add_error(
                        "PROPERTY_UNIT_CHANGED",
                        f"Unit changed for {old.name}",
                        location,
                    )

                if new.allowed_values:

                    if (
                        not old.allowed_values
                        or not all(
                            value in new.allowed_values
                            for value in old.allowed_values
                        )
                    ):

                        add_error(
                            "PROPERTY_VALUES_RESTRICTED",
                            (
                                f"Allowed values became "
                                f"more restrictive for {old.name}"
                            ),
                            location,
                        )

            for new in new_properties:

                if (
                    new.name not in old_names
                    and new.required
                ):

                    add_error(
                        "NEW_REQUIRED_PROPERTY",
                        (
                            f"New property {new.name} cannot "
                            "be required without migration"
                        ),
                        location,
                    )

        for old in active.entity_types:

            location = f"entity_types.{old.name}"

            new = proposed_entities.get(old.name)

            if new is None:

                add_error(
                    "ENTITY_TYPE_REMOVED",
                    f"Entity type {old.name} was removed",
                    location,
                )

                continue

            check_properties(
                old.properties,
                new.properties,
                location,
            )

            old_identity = [
                rule.model_dump()
                for rule in old.identity_rules
            ]

            new_identity = [
                rule.model_dump()
                for rule in new.identity_rules
            ]

            if old_identity != new_identity:

                add_error(
                    "IDENTITY_RULE_CHANGED",
                    "Identity rule changes require migration",
                    location,
                )

        for old in active.relationship_types:

            location = (
                f"relationship_types.{old.name}"
            )

            new = proposed_relationships.get(old.name)

            if new is None:

                add_error(
                    "RELATIONSHIP_TYPE_REMOVED",
                    (
                        f"Relationship type {old.name} "
                        "was removed"
                    ),
                    location,
                )

                continue

            check_properties(
                old.properties,
                new.properties,
                location,
            )

            new_constraints = {
                (
                    constraint.source_entity_type,
                    constraint.target_entity_type,
                ): constraint
                for constraint in new.constraints
            }

            for old_constraint in old.constraints:

                key = (
                    old_constraint.source_entity_type,
                    old_constraint.target_entity_type,
                )

                new_constraint = new_constraints.get(key)

                if new_constraint is None:

                    add_error(
                        "RELATIONSHIP_CONSTRAINT_REMOVED",
                        f"Constraint {key} was removed",
                        location,
                    )

                    continue

                if (
                    old_constraint.cardinality
                    != new_constraint.cardinality
                ):

                    add_error(
                        "CARDINALITY_CHANGED",
                        (
                            "Cardinality changes require "
                            "migration review"
                        ),
                        location,
                    )

                if (
                    old_constraint.allow_self_relationship
                    and not new_constraint.allow_self_relationship
                ):

                    add_error(
                        "SELF_RELATIONSHIP_RESTRICTED",
                        "Existing self relationships may be invalid",
                        location,
                    )

    # ========================================================
    # Validate a proposal
    # ========================================================

    def validate_proposal(
        self,
        ontology: OntologyDefinition,
    ) -> OntologyValidationResult:

        result = self.validator.validate(
            ontology
        )

        return self._validate_lifecycle(
            ontology,
            result,
        )
    def build_extension(
        self,
        base_version: str,
        new_version: str,
        changes: list[OntologyChange],
        entity_types: list[EntityTypeDefinition] | None = None,
        relationship_types: list[RelationshipTypeDefinition] | None = None,
        source_documents: list[OntologySourceDocument] | None = None,
        competency_questions: list[CompetencyQuestion] | None = None,
    ) -> OntologyDefinition:

        active = self.get_active()

        if active is None:
            raise OntologyManagerError(
                "No active ontology to extend."
            )

        if active.version != base_version:
            raise OntologyManagerError(
                f"Active ontology is {active.version}, "
                f"not {base_version}."
            )

        entity_types = entity_types or []
        relationship_types = relationship_types or []
        source_documents = source_documents or []
        competency_questions = competency_questions or []

        if not entity_types and not relationship_types:
            raise OntologyManagerError(
                "At least one new entity or relationship "
                "type is required."
            )

        existing_entities = {
            item.name for item in active.entity_types
        }

        existing_relationships = {
            item.name for item in active.relationship_types
        }

        for item in entity_types:
            if item.name in existing_entities:
                raise OntologyManagerError(
                    f"Entity type already exists: {item.name}"
                )
            existing_entities.add(item.name)

        for item in relationship_types:
            if item.name in existing_relationships:
                raise OntologyManagerError(
                    f"Relationship type already exists: {item.name}"
                )
            existing_relationships.add(item.name)

        expected_changes = {
            (ChangeType.ADD_ENTITY_TYPE, item.name)
            for item in entity_types
        } | {
            (ChangeType.ADD_RELATIONSHIP_TYPE, item.name)
            for item in relationship_types
        }

        supplied_changes = {
            (change.change_type, change.target)
            for change in changes
        }

        if (
            supplied_changes != expected_changes
            or len(changes) != len(expected_changes)
            or any(
                change.breaking_change
                or change.migration_required
                for change in changes
            )
        ):
            raise OntologyManagerError(
                "Changes must describe exactly the new "
                "entity and relationship types."
            )

        payload = active.model_dump()

        payload.update({
            "version": new_version,
            "parent_version": active.version,
            "status": OntologyStatus.PROPOSED,
            "approval": None,
            "changes": [
                item.model_dump() for item in changes
            ],
        })

        payload["entity_types"].extend(
            item.model_dump() for item in entity_types
        )

        payload["relationship_types"].extend(
            item.model_dump() for item in relationship_types
        )

        existing_sources = {
            (item.document_id, item.content_hash)
            for item in active.source_documents
        }

        for item in source_documents:
            key = (item.document_id, item.content_hash)

            if key not in existing_sources:
                payload["source_documents"].append(
                    item.model_dump()
                )
                existing_sources.add(key)

        payload["competency_questions"].extend(
            item.model_dump()
            for item in competency_questions
        )

        return OntologyDefinition.model_validate(payload)

    # ========================================================
    # Submit a proposal
    # ========================================================

    def submit_proposal(
        self,
        ontology: OntologyDefinition,
    ) -> dict:

        if (
            ontology.status != OntologyStatus.PROPOSED
            or ontology.approval is not None
        ):

            raise OntologyManagerError(
                "Only unapproved proposals may be submitted"
            )

        # Lifecycle metadata is assigned by Python,
        # not trusted from the agent.

        payload = ontology.model_dump()

        payload.update({
            "ontology_id": str(uuid4()),
            "status": OntologyStatus.PROPOSED,
            "approval": None,
            "created_at": self._now(),
            "updated_at": self._now(),
        })

        proposal = OntologyDefinition.model_validate(
            payload
        )

        with self._lifecycle_lock():

            result = self.validate_proposal(
                proposal
            )

            if not result.valid:

                return {
                    "status": "validation_failed",
                    "saved": False,
                    "validation": result.model_dump(
                        mode="json"
                    ),
                }

            self.storage.save_proposal(
                proposal
            )

        return {
            "status": "awaiting_human_approval",
            "saved": True,
            "proposal": self._summary(proposal),
            "validation": result.model_dump(
                mode="json"
            ),
        }

    # ========================================================
    # Read operations
    # ========================================================

    def list_proposals(self) -> list[dict]:

        return [
            self._summary(proposal)
            for proposal in self.storage.list_proposals()
        ]

    def get_proposal(
        self,
        ontology_id: str,
    ) -> OntologyDefinition:

        return self.storage.get_proposal(
            ontology_id
        )

    def get_active(
        self,
    ) -> OntologyDefinition | None:

        return self.storage.get_active()

    def get_status(self) -> dict:

        return self.storage.get_statistics()

    # ========================================================
    # Human approval
    # ========================================================

    def approve_proposal(
        self,
        ontology_id: str,
        approved_by: str,
        notes: str | None = None,
    ) -> dict:

        if not approved_by.strip():

            raise OntologyManagerError(
                "Approver name is required"
            )

        with self._lifecycle_lock():

            pending_ids = {
                proposal.ontology_id
                for proposal in self.storage.list_proposals()
            }

            if ontology_id not in pending_ids:

                raise OntologyManagerError(
                    "Proposal is not pending approval"
                )

            proposal = self.storage.get_proposal(
                ontology_id
            )

            # Revalidate at approval time because the
            # active ontology or source revisions may
            # have changed since submission.

            result = self.validate_proposal(
                proposal
            )

            if not result.valid:

                return {
                    "status": "approval_blocked",
                    "approved": False,
                    "validation": result.model_dump(
                        mode="json"
                    ),
                }

            payload = proposal.model_dump()

            payload.update({
                "status": OntologyStatus.APPROVED,
                "approval": OntologyApproval(
                    approved_by=approved_by,
                    notes=notes,
                ).model_dump(),
                "updated_at": self._now(),
            })

            approved = (
                OntologyDefinition.model_validate(
                    payload
                )
            )

            self.storage.save_approved(
                approved
            )

            pointer = self.storage.set_active(
                approved.version
            )

        return {
            "status": "approved_and_activated",
            "approved": True,
            "ontology": self._summary(approved),
            "active": pointer,
        }

    # ========================================================
    # Human rejection
    # ========================================================

    def reject_proposal(
        self,
        ontology_id: str,
        reason: str,
    ) -> dict:

        if not reason.strip():

            raise OntologyManagerError(
                "Rejection reason is required"
            )

        with self._lifecycle_lock():

            pending_ids = {
                proposal.ontology_id
                for proposal in self.storage.list_proposals()
            }

            if ontology_id not in pending_ids:

                raise OntologyManagerError(
                    "Proposal is not pending review"
                )

            proposal = self.storage.get_proposal(
                ontology_id
            )

            payload = proposal.model_dump()

            payload.update({
                "status": OntologyStatus.REJECTED,
                "approval": None,
                "updated_at": self._now(),
            })

            rejected = (
                OntologyDefinition.model_validate(
                    payload
                )
            )

            self.storage.archive_rejected(
                rejected,
                reason,
            )

        return {
            "status": "rejected",
            "ontology_id": ontology_id,
            "reason": reason,
        }


# ============================================================
# Human-controlled CLI
# ============================================================


def main():

    parser = argparse.ArgumentParser(
        description="GraphClaw ontology manager"
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    commands.add_parser("status")
    commands.add_parser("list")
    commands.add_parser("active")
    commands.add_parser("schema")

    show = commands.add_parser("show")

    show.add_argument(
        "ontology_id"
    )

    approve = commands.add_parser("approve")

    approve.add_argument(
        "ontology_id"
    )

    approve.add_argument(
        "--approved-by",
        required=True,
    )

    approve.add_argument(
        "--notes",
        default=None,
    )

    reject = commands.add_parser("reject")

    reject.add_argument(
        "ontology_id"
    )

    reject.add_argument(
        "--reason",
        required=True,
    )

    args = parser.parse_args()

    manager = OntologyManager()

    if args.command == "status":

        result = manager.get_status()

    elif args.command == "list":

        result = manager.list_proposals()

    elif args.command == "schema":

        result = manager.get_schema()

    elif args.command == "active":

        active = manager.get_active()

        result = (
            active.model_dump(mode="json")
            if active is not None
            else None
        )

    elif args.command == "show":

        result = manager.get_proposal(
            args.ontology_id
        ).model_dump(mode="json")

    elif args.command == "approve":

        proposal = manager.get_proposal(
            args.ontology_id
        )

        print(
            json.dumps(
                manager._summary(proposal),
                indent=2,
            )
        )

        confirmation = input(
            "\nType APPROVE to approve and activate: "
        )

        if confirmation != "APPROVE":

            print("Approval cancelled.")
            return

        result = manager.approve_proposal(
            ontology_id=args.ontology_id,
            approved_by=args.approved_by,
            notes=args.notes,
        )

    elif args.command == "reject":

        result = manager.reject_proposal(
            ontology_id=args.ontology_id,
            reason=args.reason,
        )

    else:

        raise OntologyManagerError(
            "Unknown command"
        )

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":

    main()
