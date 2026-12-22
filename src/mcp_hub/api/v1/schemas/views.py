"""Response bodies. Built from database rows; none of them carries a secret."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mcp_hub.domain.policies.models import PolicyDecision, PolicyDocument


class _View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ServerView(_View):
    id: UUID
    slug: str
    name: str
    endpoint: str | None
    transport: str
    status: str
    configuration: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class HealthView(BaseModel):
    state: str
    last_error: str | None = None
    connected_at: str | None = None
    consecutive_failures: int = 0


class DiscoveryView(BaseModel):
    added: list[str]
    changed: list[str]
    restored: list[str]
    removed: list[str]
    unchanged: list[str]
    rejected: dict[str, str]


class ToolView(_View):
    id: UUID
    server_id: UUID
    name: str
    internal_identifier: str
    description: str | None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    schema_fingerprint: str
    permission_classification: str
    availability: str
    discovered_at: datetime
    updated_at: datetime
    access: PolicyDecision | None = None


class ExecutionView(_View):
    id: UUID
    user_id: UUID
    server_id: UUID
    tool_id: UUID
    correlation_id: str
    idempotency_key: str | None
    operation_type: str
    execution_status: str
    input_redacted: dict[str, Any]
    output_redacted: dict[str, Any] | None
    policy_decision: dict[str, Any] | None
    error_category: str | None
    error_message: str | None
    attempts: int
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None


class ApprovalView(_View):
    id: UUID
    execution_id: UUID
    requested_by: UUID
    approved_by: UUID | None
    status: str
    reason: str | None
    arguments_digest: str
    created_at: datetime
    resolved_at: datetime | None


class PolicyView(_View):
    id: UUID
    name: str
    policy_definition: PolicyDocument
    enabled: bool
    created_at: datetime
    updated_at: datetime


class AuditEventView(_View):
    id: UUID
    event_type: str
    actor_id: UUID | None
    correlation_id: str | None
    metadata: dict[str, Any]
    created_at: datetime

    @classmethod
    def of(cls, event: Any) -> "AuditEventView":
        return cls(
            id=event.id,
            event_type=event.event_type,
            actor_id=event.actor_id,
            correlation_id=event.correlation_id,
            metadata=event.metadata_,
            created_at=event.created_at,
        )


class ErrorBody(BaseModel):
    category: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorBody
