"""Audit event types. One name per event, used by every writer and reader."""

from enum import StrEnum


class AuditEventType(StrEnum):
    SERVER_REGISTERED = "server.registered"
    SERVER_UPDATED = "server.updated"
    SERVER_DELETED = "server.deleted"
    SERVER_CONNECTED = "server.connected"
    SERVER_CONNECTION_FAILED = "server.connection_failed"
    SERVER_DISCONNECTED = "server.disconnected"
    TOOLS_DISCOVERED = "tools.discovered"
    TOOL_SCHEMA_CHANGED = "tool.schema_changed"
    POLICY_CREATED = "policy.created"
    POLICY_UPDATED = "policy.updated"
    POLICY_DELETED = "policy.deleted"
    EXECUTION_REQUESTED = "execution.requested"
    EXECUTION_DENIED = "execution.denied"
    EXECUTION_REJECTED_INPUT = "execution.rejected_input"
    EXECUTION_AWAITING_APPROVAL = "execution.awaiting_approval"
    EXECUTION_COMPLETED = "execution.completed"
    EXECUTION_CANCELLED = "execution.cancelled"
    EXECUTION_RATE_LIMITED = "execution.rate_limited"
    APPROVAL_GRANTED = "approval.granted"
    APPROVAL_REJECTED = "approval.rejected"
