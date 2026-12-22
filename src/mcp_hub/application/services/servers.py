"""Server registration, connection life cycle and tool discovery."""

from typing import Any
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.application.schemas import ServerCreate, ServerUpdate
from mcp_hub.application.services.base import Service
from mcp_hub.application.services.credentials import build_auth, validate_credential_kind
from mcp_hub.application.services.registry import apply_discovery
from mcp_hub.core.exceptions import ConflictError, HubError
from mcp_hub.domain.audit.models import AuditEventType
from mcp_hub.domain.servers.models import ConnectionState, ServerConfiguration, Transport
from mcp_hub.infrastructure.database.models import ExecutionRecord, McpServer, ServerCredential
from mcp_hub.infrastructure.database.repositories.base import get_or_raise
from mcp_hub.mcp.client.connection import ServerConnection
from mcp_hub.mcp.transports.factory import ConnectionTarget
from mcp_hub.security.authentication.principal import Principal


class ServerService(Service):
    async def register(self, principal: Principal, command: ServerCreate) -> McpServer:
        self._hub.connections.factory.validate(command.transport, command.endpoint, command.configuration)
        if command.credential is not None:
            self._hub.credentials.validate_reference(command.credential.reference)
            validate_credential_kind(command.credential.kind, command.endpoint is not None)
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = McpServer(
                organization_id=principal.organization_id,
                slug=command.slug,
                name=command.name,
                endpoint=command.endpoint,
                transport=command.transport.value,
                status=ConnectionState.DISCONNECTED.value,
                configuration=command.configuration.model_dump(mode="json"),
            )
            session.add(server)
            await _flush_unique(session, f"a server named '{command.slug}' already exists")
            if command.credential is not None:
                session.add(_credential_row(principal.organization_id, server.id, command))
            self._audit(session, principal, AuditEventType.SERVER_REGISTERED, server_id=str(server.id))
        return server

    async def list(self, principal: Principal) -> list[McpServer]:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return list((await session.scalars(select(McpServer).order_by(McpServer.slug))).all())

    async def get(self, principal: Principal, server_id: UUID) -> McpServer:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            return await get_or_raise(session, McpServer, server_id, "server")

    async def update(self, principal: Principal, server_id: UUID, command: ServerUpdate) -> McpServer:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = await get_or_raise(session, McpServer, server_id, "server")
            configuration = command.configuration or ServerConfiguration.model_validate(server.configuration)
            endpoint = command.endpoint if command.endpoint is not None else server.endpoint
            self._hub.connections.factory.validate(Transport(server.transport), endpoint, configuration)
            server.endpoint = endpoint
            server.configuration = configuration.model_dump(mode="json")
            server.name = command.name or server.name
            self._audit(session, principal, AuditEventType.SERVER_UPDATED, server_id=str(server_id))
        await self._hub.connections.disconnect(principal.organization_id, server_id)
        return server

    async def delete(self, principal: Principal, server_id: UUID) -> None:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = await get_or_raise(session, McpServer, server_id, "server")
            used = await session.scalar(select(exists().where(ExecutionRecord.server_id == server_id)))
            if used:
                raise ConflictError("server has execution history; disconnect it instead of deleting it")
            await session.delete(server)
            self._audit(session, principal, AuditEventType.SERVER_DELETED, server_id=str(server_id))
        await self._hub.connections.disconnect(principal.organization_id, server_id)

    async def _target(self, session: AsyncSession, server: McpServer) -> ConnectionTarget:
        credential = await session.scalar(select(ServerCredential).where(ServerCredential.server_id == server.id))
        auth = build_auth(
            server, credential, self._hub.credentials, allow_insecure_http=self._hub.settings.allow_insecure_http
        )
        return ConnectionTarget(
            organization_id=server.organization_id,
            server_id=server.id,
            slug=server.slug,
            transport=Transport(server.transport),
            endpoint=server.endpoint,
            configuration=ServerConfiguration.model_validate(server.configuration),
            auth=auth,
        )

    async def connect(self, principal: Principal, server_id: UUID) -> ServerConnection:
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = await get_or_raise(session, McpServer, server_id, "server")
            target = await self._target(session, server)
        try:
            connection = await self._hub.connections.connect(target)
        except HubError as exc:
            self._hub.metrics.connection_failures.add(1, {"server": target.slug})
            await self._record_status(principal, server_id, AuditEventType.SERVER_CONNECTION_FAILED, exc.message)
            raise
        await self._record_status(principal, server_id, AuditEventType.SERVER_CONNECTED, None)
        return connection

    async def ensure_connected(self, principal: Principal, server_id: UUID) -> ServerConnection:
        connection = self._hub.connections.get(principal.organization_id, server_id)
        if connection is not None and connection.is_usable:
            return connection
        return await self.connect(principal, server_id)

    async def disconnect(self, principal: Principal, server_id: UUID) -> None:
        await self.get(principal, server_id)
        await self._hub.connections.disconnect(principal.organization_id, server_id)
        await self._record_status(principal, server_id, AuditEventType.SERVER_DISCONNECTED, None)

    async def _record_status(
        self, principal: Principal, server_id: UUID, event: AuditEventType, error: str | None
    ) -> None:
        state = self.state(principal, server_id)
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = await get_or_raise(session, McpServer, server_id, "server")
            server.status = state.value
            self._audit(session, principal, event, server_id=str(server_id), state=state.value, error=error)

    def state(self, principal: Principal, server_id: UUID) -> ConnectionState:
        connection = self._hub.connections.get(principal.organization_id, server_id)
        return connection.state if connection is not None else ConnectionState.DISCONNECTED

    def health(self, principal: Principal, server_id: UUID) -> dict[str, Any]:
        connection = self._hub.connections.get(principal.organization_id, server_id)
        if connection is None:
            return {"state": ConnectionState.DISCONNECTED.value, "last_error": None}
        return connection.health()

    async def discover(self, principal: Principal, server_id: UUID) -> dict[str, Any]:
        connection = await self.ensure_connected(principal, server_id)
        discovered = await connection.list_tools(self._hub.settings.connect_timeout_seconds)
        async with self._hub.database.tenant_session(principal.organization_id) as session:
            server = await get_or_raise(session, McpServer, server_id, "server")
            summary = await apply_discovery(session, server, discovered)
            self._audit(session, principal, AuditEventType.TOOLS_DISCOVERED, server_id=str(server_id), **summary)
        return summary


def _credential_row(organization_id: UUID, server_id: UUID, command: ServerCreate) -> ServerCredential:
    assert command.credential is not None
    credential = command.credential
    return ServerCredential(
        organization_id=organization_id,
        server_id=server_id,
        kind=credential.kind.value,
        issuer=credential.issuer,
        credential_reference=credential.reference,
        parameters={"client_id": credential.client_id, "scopes": credential.scopes},
        expires_at=credential.expires_at,
    )


async def _flush_unique(session: AsyncSession, message: str) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError(message) from exc
