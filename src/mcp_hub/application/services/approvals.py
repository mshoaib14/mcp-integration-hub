"""Approval of sensitive executions.

An approval is bound to the exact arguments that were requested (by digest),
cannot be granted by the requester, and re-checks the policy at the moment of
approval so a rule added since the request still applies.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.application.context import HubContext
from mcp_hub.application.services.base import Service
from mcp_hub.application.services.executions import (
    ExecutionService,
    arguments_digest,
    fail,
    load_tool_context,
    move,
)
from mcp_hub.core.exceptions import AccessDeniedError, ConflictError, ErrorCategory, NotFoundError
from mcp_hub.domain.approvals.models import APPROVAL_TRANSITIONS, ApprovalStatus
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.domain.executions.models import ExecutionStatus
from mcp_hub.domain.policies.models import Effect
from mcp_hub.infrastructure.database.models import ApprovalRequest, ExecutionRecord, McpTool, User
from mcp_hub.infrastructure.database.repositories.base import get_or_raise
from mcp_hub.infrastructure.database.repositories.policies import enabled_policies
from mcp_hub.security.authentication.principal import Principal
from mcp_hub.security.authorization.policy_engine import evaluate_rules


def _resolve(approval: ApprovalRequest, status: ApprovalStatus, principal: Principal, reason: str | None) -> None:
    APPROVAL_TRANSITIONS.ensure(ApprovalStatus(approval.status), status)
    approval.status = status.value
    approval.approved_by = principal.user_id
    approval.reason = reason
    approval.pending_arguments = None
    approval.resolved_at = datetime.now(UTC)


class ApprovalService(Service):
    def __init__(self, hub: HubContext, executions: ExecutionService) -> None:
        super().__init__(hub)
        self._executions = executions

    async def list(self, principal: Principal, *, status: ApprovalStatus | None, limit: int) -> list[ApprovalRequest]:
        query = select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc()).limit(limit)
        if status is not None:
            query = query.where(ApprovalRequest.status == status.value)
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return list((await session.scalars(query)).all())

    async def get(self, principal: Principal, approval_id: UUID) -> ApprovalRequest:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return await get_or_raise(session, ApprovalRequest, approval_id, "approval")

    async def approve(self, principal: Principal, approval_id: UUID, reason: str | None) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            approval, record = await self._pending(session, principal, approval_id)
            arguments = dict(approval.pending_arguments or {})
            if arguments_digest(arguments) != record.arguments_digest:
                raise ConflictError("approved arguments do not match the requested call")
            if not await self._still_allowed(session, record):
                _resolve(approval, ApprovalStatus.REJECTED, principal, "policy no longer allows this call")
                fail(record, ErrorCategory.AUTHORIZATION, "policy no longer allows this call")
                self._audit(session, principal, AuditEventType.APPROVAL_REJECTED, approval_id=str(approval.id))
                return record
            _resolve(approval, ApprovalStatus.APPROVED, principal, reason)
            move(record, ExecutionStatus.RUNNING)
            self._audit(session, principal, AuditEventType.APPROVAL_GRANTED, approval_id=str(approval.id))
        return await self._executions.run(principal, record.id, arguments)

    async def reject(self, principal: Principal, approval_id: UUID, reason: str | None) -> ExecutionRecord:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            approval, record = await self._pending(session, principal, approval_id)
            _resolve(approval, ApprovalStatus.REJECTED, principal, reason)
            fail(record, ErrorCategory.AUTHORIZATION, "approval rejected")
            self._audit(session, principal, AuditEventType.APPROVAL_REJECTED, approval_id=str(approval.id))
        return record

    async def _pending(
        self, session: AsyncSession, principal: Principal, approval_id: UUID
    ) -> tuple[ApprovalRequest, ExecutionRecord]:
        query = select(ApprovalRequest).where(ApprovalRequest.id == approval_id).with_for_update()
        approval = await session.scalar(query)
        if approval is None:
            raise NotFoundError("approval not found")
        if approval.status != ApprovalStatus.PENDING:
            raise ConflictError(f"approval is already {approval.status}")
        if approval.requested_by == principal.user_id:
            raise AccessDeniedError("the requester cannot approve or reject their own request")
        record = await get_or_raise(session, ExecutionRecord, approval.execution_id, "execution")
        return approval, record

    async def _still_allowed(self, session: AsyncSession, record: ExecutionRecord) -> bool:
        """Re-check the rules for the requester (not the approver), as they stand now."""
        tool = await get_or_raise(session, McpTool, record.tool_id, "tool")
        requester = await get_or_raise(session, User, record.user_id, "user")
        _, _, subject = requester.external_identity.partition("|")
        context = await load_tool_context(session, tool)
        decision = evaluate_rules(await enabled_policies(session), subject=subject, call=context.call)
        return decision.effect is not Effect.DENY
