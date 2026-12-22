from uuid import UUID

from fastapi import APIRouter, status

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Manager, Reader
from mcp_hub.api.v1.schemas.views import PolicyView
from mcp_hub.application.schemas import PolicyCreate, PolicyUpdate

router = APIRouter(prefix="/policies", tags=["policies"])


@router.get("")
async def list_policies(principal: Reader, services: ServicesDep) -> list[PolicyView]:
    return [PolicyView.model_validate(policy) for policy in await services.policies.list(principal)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_policy(command: PolicyCreate, principal: Manager, services: ServicesDep) -> PolicyView:
    return PolicyView.model_validate(await services.policies.create(principal, command))


@router.patch("/{policy_id}")
async def update_policy(
    policy_id: UUID, command: PolicyUpdate, principal: Manager, services: ServicesDep
) -> PolicyView:
    return PolicyView.model_validate(await services.policies.update(principal, policy_id, command))


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(policy_id: UUID, principal: Manager, services: ServicesDep) -> None:
    await services.policies.delete(principal, policy_id)
