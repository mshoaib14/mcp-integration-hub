"""The execution gateway: the one path every tool call takes.

submit: rate limit → resolve tool → record → validate → authorize →
(await approval | run) → record outcome → audit and telemetry.

The database transaction is never held open while a remote call is in flight.
"""

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.application.context import HubContext
from mcp_hub.application.schemas import ExecutionCreate
from mcp_hub.application.services.base import Service
from mcp_hub.application.services.invocation import CallPlan, Outcome, cancelled, invoke
from mcp_hub.application.services.registry import resolve_tool
from mcp_hub.application.services.servers import ServerService
from mcp_hub.core.exceptions import (
    AccessDeniedError,
    ConflictError,
    ErrorCategory,
    HubError,
    InvalidInputError,
    NotFoundError,
)
from mcp_hub.core.logging import correlation_id_var
from mcp_hub.domain.approvals.models import ApprovalStatus
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.domain.executions.models import EXECUTION_TRANSITIONS, ExecutionStatus, OperationType
from mcp_hub.domain.policies.models import Effect, PolicyDecision
from mcp_hub.domain.servers.models import ServerConfiguration
from mcp_hub.domain.tools.models import PermissionLevel
from mcp_hub.infrastructure.database.models import ApprovalRequest, ExecutionRecord, McpServer, McpTool
from mcp_hub.infrastructure.database.repositories.base import get_or_raise
from mcp_hub.infrastructure.database.repositories.policies import enabled_policies
from mcp_hub.infrastructure.redis.rate_limiter import enforce_rate_limit
from mcp_hub.infrastructure.telemetry.setup import tracer
from mcp_hub.mcp.registry.schema_validation import validate_arguments
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.authorization.policy_engine import ToolCall, evaluate
from mcp_hub.security.redaction import redact

logger = logging.getLogger(__name__)

CORRELATION_META_KEY = "io.github.mshoaib14.mcp-hub/correlationId"
CANCELLABLE_BEFORE_RUN = frozenset({ExecutionStatus.PENDING, ExecutionStatus.AWAITING_APPROVAL})
OPERATION_FOR_LEVEL = {
    PermissionLevel.READ_ONLY: OperationType.READ,
    PermissionLevel.WRITE: OperationType.WRITE,
    PermissionLevel.ADMIN: OperationType.ADMIN,
}
REJECTION_ERRORS: dict[str, type[HubError]] = {
    ErrorCategory.VALIDATION.value: InvalidInputError,
    ErrorCategory.AUTHORIZATION.value: AccessDeniedError,
}


def arguments_digest(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def move(record: ExecutionRecord, target: ExecutionStatus) -> None:
    current = ExecutionStatus(record.execution_status)
    record.execution_status = EXECUTION_TRANSITIONS.ensure(current, target).value


def fail(record: ExecutionRecord, category: ErrorCategory, message: str) -> None:
    move(record, ExecutionStatus.FAILED)
    record.error_category = category.value
    record.error_message = message
    record.completed_at = datetime.now(UTC)


@dataclass(frozen=True)
class ToolContext:
    tool: McpTool
    server: McpServer
    configuration: ServerConfiguration
    permission: PermissionLevel

    @property
    def call(self) -> ToolCall:
        return ToolCall(self.tool.internal_identifier, self.server.slug, self.permission)


async def load_tool_context(session: AsyncSession, tool: McpTool) -> ToolContext:
    server = await get_or_raise(session, McpServer, tool.server_id, "server")
    configuration = ServerConfiguration.model_validate(server.configuration)
    return ToolContext(tool, server, configuration, PermissionLevel(tool.permission_classification))


class ExecutionService(Service):
    def __init__(self, hub: HubContext, servers: ServerService) -> None:
        super().__init__(hub)
        self._servers = servers
        self._running: dict[UUID, asyncio.Task[Outcome]] = {}

    async def submit(self, principal: Principal, command: ExecutionCreate) -> ExecutionRecord:
        replay = await self._replay(principal, command.idempotency_key)
        if replay is not None:
            if replay.arguments_digest != arguments_digest(command.arguments):
                raise ConflictError("this idempotency key was used with different arguments")
            return replay
        record = await self._prepare(principal, command)
        rejection = REJECTION_ERRORS.get(record.error_category or "")
        if rejection is not None:
            raise rejection(record.error_message or "execution rejected", details={"execution_id": str(record.id)})
        if record.execution_status != ExecutionStatus.RUNNING:
            return record
        return await self.run(principal, record.id, command.arguments)

    async def _replay(self, principal: Principal, key: str | None) -> ExecutionRecord | None:
        if key is None:
            return None
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return await session.scalar(select(ExecutionRecord).where(ExecutionRecord.idempotency_key == key))

    async def _prepare(self, principal: Principal, command: ExecutionCreate) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            tool = await resolve_tool(session, tool_id=command.tool_id, identifier=command.tool)
            context = await load_tool_context(session, tool)
            await enforce_rate_limit(
                self._hub.rate_limiter,
                str(principal.organization_id),
                self._hub.settings.rate_limit_per_minute,
                is_write=context.permission.is_write,
            )
            record = self._new_record(principal, context, command)
            session.add(record)
            await _flush_idempotent(session)
            self._audit(session, principal, AuditEventType.EXECUTION_REQUESTED, execution_id=str(record.id))
            await self._validate_and_authorize(session, principal, record, context, command.arguments)
        return record

    def _new_record(self, principal: Principal, context: ToolContext, command: ExecutionCreate) -> ExecutionRecord:
        assert principal.user_id is not None
        return ExecutionRecord(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            server_id=context.server.id,
            tool_id=context.tool.id,
            correlation_id=correlation_id_var.get() or "",
            idempotency_key=command.idempotency_key,
            operation_type=OPERATION_FOR_LEVEL[context.permission].value,
            execution_status=ExecutionStatus.PENDING.value,
            arguments_digest=arguments_digest(command.arguments),
            input_redacted=redact(command.arguments),
            attempts=0,
        )

    async def _validate_and_authorize(
        self,
        session: AsyncSession,
        principal: Principal,
        record: ExecutionRecord,
        context: ToolContext,
        arguments: dict[str, Any],
    ) -> None:
        move(record, ExecutionStatus.VALIDATING)
        try:
            validate_arguments(
                context.tool.input_schema, arguments, reject_unknown=context.configuration.reject_unknown_arguments
            )
        except InvalidInputError as exc:
            fail(record, ErrorCategory.VALIDATION, exc.message)
            self._audit(session, principal, AuditEventType.EXECUTION_REJECTED_INPUT, execution_id=str(record.id))
            return
        move(record, ExecutionStatus.AUTHORIZING)
        decision = evaluate(await enabled_policies(session), principal=principal, call=context.call)
        record.policy_decision = decision.model_dump(mode="json")
        self._apply_decision(session, principal, record, decision, arguments)

    def _apply_decision(
        self,
        session: AsyncSession,
        principal: Principal,
        record: ExecutionRecord,
        decision: PolicyDecision,
        arguments: dict[str, Any],
    ) -> None:
        if decision.effect is Effect.DENY:
            fail(record, ErrorCategory.AUTHORIZATION, decision.reason)
            self._hub.metrics.authorization_denials.add(1)
            self._audit(
                session, principal, AuditEventType.EXECUTION_DENIED, execution_id=str(record.id), reason=decision.reason
            )
            return
        if decision.effect is Effect.REQUIRE_APPROVAL:
            move(record, ExecutionStatus.AWAITING_APPROVAL)
            session.add(_approval_for(principal, record, arguments))
            self._audit(session, principal, AuditEventType.EXECUTION_AWAITING_APPROVAL, execution_id=str(record.id))
            return
        move(record, ExecutionStatus.RUNNING)

    async def run(self, principal: Principal, execution_id: UUID, arguments: dict[str, Any]) -> ExecutionRecord:
        """Call the tool for an execution already in RUNNING, then record the outcome."""
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            record = await get_or_raise(session, ExecutionRecord, execution_id, "execution")
            context = await load_tool_context(session, await get_or_raise(session, McpTool, record.tool_id, "tool"))
        plan = self._plan(context, arguments, record.correlation_id)
        attributes = {
            "tool": context.tool.internal_identifier,
            "server": context.server.slug,
            "execution_id": str(execution_id),
            "correlation_id": record.correlation_id,
        }
        with tracer().start_as_current_span("tool.execute", attributes=attributes):
            outcome = await self._call(principal, execution_id, context, plan)
        return await self._finish(principal, execution_id, outcome)

    def _plan(self, context: ToolContext, arguments: dict[str, Any], correlation_id: str) -> CallPlan:
        settings = self._hub.settings
        name = context.tool.name
        safe = context.permission is PermissionLevel.READ_ONLY or name in context.configuration.idempotent_tools
        timeout = context.configuration.tool_timeouts_seconds.get(name, settings.default_tool_timeout_seconds)
        return CallPlan(
            name, arguments, timeout, safe, settings.max_safe_retries + 1, {CORRELATION_META_KEY: correlation_id}
        )

    async def _call(self, principal: Principal, execution_id: UUID, context: ToolContext, plan: CallPlan) -> Outcome:
        try:
            connection = await self._servers.ensure_connected(principal, context.server.id)
        except HubError as exc:
            # Nothing was sent, so this is a plain failure even for writes.
            return Outcome(ExecutionStatus.FAILED, 0, error_category=exc.category, error_message=exc.message)
        task = asyncio.create_task(invoke(connection, plan))
        self._running[execution_id] = task
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.shield(self._finish(principal, execution_id, cancelled(plan, 1)))
            raise
        finally:
            self._running.pop(execution_id, None)
        return cancelled(plan, 1) if task.cancelled() else task.result()

    async def _finish(self, principal: Principal, execution_id: UUID, outcome: Outcome) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            record = await get_or_raise(session, ExecutionRecord, execution_id, "execution")
            if ExecutionStatus(record.execution_status) is not ExecutionStatus.RUNNING:
                return record
            move(record, outcome.status)
            _store_outcome(record, outcome)
            self._audit(
                session,
                principal,
                AuditEventType.EXECUTION_COMPLETED,
                execution_id=str(record.id),
                status=outcome.status.value,
            )
        self._record_metrics(record, outcome)
        return record

    def _record_metrics(self, record: ExecutionRecord, outcome: Outcome) -> None:
        attributes = {"status": outcome.status.value, "operation": record.operation_type}
        self._hub.metrics.tool_invocations.add(1, attributes)
        self._hub.metrics.tool_duration_ms.record(record.duration_ms or 0, attributes)
        self._hub.metrics.retries.add(max(outcome.attempts - 1, 0), attributes)
        if outcome.error_category is ErrorCategory.TIMEOUT:
            self._hub.metrics.timeouts.add(1, attributes)

    async def cancel(self, principal: Principal, execution_id: UUID) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            record = await _locked(session, execution_id)
            status = ExecutionStatus(record.execution_status)
            if status in CANCELLABLE_BEFORE_RUN:
                await self._cancel_waiting(session, principal, record)
                return record
        task = self._running.get(execution_id)
        if status is not ExecutionStatus.RUNNING:
            raise ConflictError(f"execution is already {status.value}")
        if task is None:
            raise ConflictError("execution is not running in this API process")
        task.cancel()
        return record

    async def _cancel_waiting(self, session: AsyncSession, principal: Principal, record: ExecutionRecord) -> None:
        move(record, ExecutionStatus.CANCELLED)
        record.completed_at = datetime.now(UTC)
        approval = await session.scalar(select(ApprovalRequest).where(ApprovalRequest.execution_id == record.id))
        if approval is not None and approval.status == ApprovalStatus.PENDING:
            approval.status = ApprovalStatus.CANCELLED.value
            approval.pending_arguments = None
            approval.resolved_at = datetime.now(UTC)
        self._audit(session, principal, AuditEventType.EXECUTION_CANCELLED, execution_id=str(record.id))

    async def get(self, principal: Principal, execution_id: UUID) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return await get_or_raise(session, ExecutionRecord, execution_id, "execution")

    async def list(self, principal: Principal, *, status: ExecutionStatus | None, limit: int) -> list[ExecutionRecord]:
        query = select(ExecutionRecord).order_by(ExecutionRecord.started_at.desc()).limit(limit)
        if status is not None:
            query = query.where(ExecutionRecord.execution_status == status.value)
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return list((await session.scalars(query)).all())


def _approval_for(principal: Principal, record: ExecutionRecord, arguments: dict[str, Any]) -> ApprovalRequest:
    assert principal.user_id is not None
    return ApprovalRequest(
        organization_id=principal.organization_id,
        execution_id=record.id,
        requested_by=principal.user_id,
        status=ApprovalStatus.PENDING.value,
        arguments_digest=record.arguments_digest,
        pending_arguments=arguments,
    )


def _store_outcome(record: ExecutionRecord, outcome: Outcome) -> None:
    completed = datetime.now(UTC)
    record.output_redacted = outcome.output
    record.error_category = outcome.error_category.value if outcome.error_category else None
    record.error_message = outcome.error_message
    record.attempts = outcome.attempts
    record.completed_at = completed
    record.duration_ms = int((completed - record.started_at).total_seconds() * 1000)


async def _locked(session: AsyncSession, execution_id: UUID) -> ExecutionRecord:
    record = await session.scalar(select(ExecutionRecord).where(ExecutionRecord.id == execution_id).with_for_update())
    if record is None:
        raise NotFoundError("execution not found")
    return record


async def _flush_idempotent(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("an execution with this idempotency key is already being created") from exc
