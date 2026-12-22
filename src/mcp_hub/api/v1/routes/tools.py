from uuid import UUID

from fastapi import APIRouter

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Reader
from mcp_hub.api.v1.schemas.views import ToolView

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/{tool_id}")
async def get_tool(tool_id: UUID, principal: Reader, services: ServicesDep) -> ToolView:
    access = await services.tools.get(principal, tool_id)
    return ToolView.model_validate(access.tool).model_copy(update={"access": access.decision})
