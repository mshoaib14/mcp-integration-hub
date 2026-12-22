from uuid import UUID

from fastapi import APIRouter, status

from mcp_hub.api.v1.dependencies import ServicesDep
from mcp_hub.api.v1.routes._common import Manager, Reader
from mcp_hub.api.v1.schemas.views import DiscoveryView, HealthView, ServerView, ToolView
from mcp_hub.application.schemas import ServerCreate, ServerUpdate

router = APIRouter(prefix="/servers", tags=["servers"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def register_server(command: ServerCreate, principal: Manager, services: ServicesDep) -> ServerView:
    return ServerView.model_validate(await services.servers.register(principal, command))


@router.get("")
async def list_servers(principal: Reader, services: ServicesDep) -> list[ServerView]:
    return [ServerView.model_validate(server) for server in await services.servers.list(principal)]


@router.get("/{server_id}")
async def get_server(server_id: UUID, principal: Reader, services: ServicesDep) -> ServerView:
    return ServerView.model_validate(await services.servers.get(principal, server_id))


@router.patch("/{server_id}")
async def update_server(
    server_id: UUID, command: ServerUpdate, principal: Manager, services: ServicesDep
) -> ServerView:
    return ServerView.model_validate(await services.servers.update(principal, server_id, command))


@router.delete("/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(server_id: UUID, principal: Manager, services: ServicesDep) -> None:
    await services.servers.delete(principal, server_id)


@router.post("/{server_id}/connect")
async def connect_server(server_id: UUID, principal: Manager, services: ServicesDep) -> HealthView:
    connection = await services.servers.connect(principal, server_id)
    return HealthView.model_validate(connection.health())


@router.post("/{server_id}/disconnect")
async def disconnect_server(server_id: UUID, principal: Manager, services: ServicesDep) -> HealthView:
    await services.servers.disconnect(principal, server_id)
    return HealthView.model_validate(services.servers.health(principal, server_id))


@router.get("/{server_id}/health")
async def server_health(server_id: UUID, principal: Reader, services: ServicesDep) -> HealthView:
    await services.servers.get(principal, server_id)
    return HealthView.model_validate(services.servers.health(principal, server_id))


@router.post("/{server_id}/discover")
async def discover_tools(server_id: UUID, principal: Manager, services: ServicesDep) -> DiscoveryView:
    return DiscoveryView.model_validate(await services.servers.discover(principal, server_id))


@router.get("/{server_id}/tools")
async def list_server_tools(server_id: UUID, principal: Reader, services: ServicesDep) -> list[ToolView]:
    access = await services.tools.for_server(principal, server_id)
    return [ToolView.model_validate(item.tool).model_copy(update={"access": item.decision}) for item in access]
