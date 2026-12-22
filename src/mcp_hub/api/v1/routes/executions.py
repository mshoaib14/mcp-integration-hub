from uuid import UUID

from fastapi import APIRouter, Response, status

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Limit, Reader
from mcp_hub.api.v1.schemas.views import ExecutionView
from mcp_hub.application.schemas import ExecutionCreate
from mcp_hub.domain.executions.models import ExecutionStatus

router = APIRouter(prefix="/executions", tags=["executions"])

# Tool scopes (tools:read / tools:write / tools:admin) are checked per tool by the policy engine.
STATUS_CODES = {
    ExecutionStatus.AWAITING_APPROVAL: status.HTTP_202_ACCEPTED,
    ExecutionStatus.RUNNING: status.HTTP_202_ACCEPTED,
}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_execution(
    command: ExecutionCreate, principal: Reader, services: ServicesDep, response: Response
) -> ExecutionView:
    record = await services.executions.submit(principal, command)
    response.status_code = STATUS_CODES.get(ExecutionStatus(record.execution_status), status.HTTP_201_CREATED)
    return ExecutionView.model_validate(record)


@router.get("")
async def list_executions(
    principal: Reader, services: ServicesDep, execution_status: ExecutionStatus | None = None, limit: Limit = 50
) -> list[ExecutionView]:
    records = await services.executions.list(principal, status=execution_status, limit=limit)
    return [ExecutionView.model_validate(record) for record in records]


@router.get("/{execution_id}")
async def get_execution(execution_id: UUID, principal: Reader, services: ServicesDep) -> ExecutionView:
    return ExecutionView.model_validate(await services.executions.get(principal, execution_id))


@router.post("/{execution_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_execution(execution_id: UUID, principal: Reader, services: ServicesDep) -> ExecutionView:
    return ExecutionView.model_validate(await services.executions.cancel(principal, execution_id))
