from uuid import UUID

from fastapi import APIRouter

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Approver, Limit, Reader
from mcp_hub.api.v1.schemas.views import ApprovalView, ExecutionView
from mcp_hub.application.schemas import ApprovalDecision
from mcp_hub.domain.approvals.models import ApprovalStatus

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("")
async def list_approvals(
    principal: Reader, services: ServicesDep, approval_status: ApprovalStatus | None = None, limit: Limit = 50
) -> list[ApprovalView]:
    approvals = await services.approvals.list(principal, status=approval_status, limit=limit)
    return [ApprovalView.model_validate(approval) for approval in approvals]


@router.get("/{approval_id}")
async def get_approval(approval_id: UUID, principal: Reader, services: ServicesDep) -> ApprovalView:
    return ApprovalView.model_validate(await services.approvals.get(principal, approval_id))


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: UUID, decision: ApprovalDecision, principal: Approver, services: ServicesDep
) -> ExecutionView:
    return ExecutionView.model_validate(await services.approvals.approve(principal, approval_id, decision.reason))


@router.post("/{approval_id}/reject")
async def reject(
    approval_id: UUID, decision: ApprovalDecision, principal: Approver, services: ServicesDep
) -> ExecutionView:
    return ExecutionView.model_validate(await services.approvals.reject(principal, approval_id, decision.reason))
