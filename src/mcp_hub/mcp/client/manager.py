"""Holds the live connections of this process, one per registered server.

Connections are keyed by server id and remember their organization; a lookup
with the wrong organization behaves as if the connection did not exist.
"""

import asyncio
from uuid import UUID

from mcp_hub.mcp.client.connection import ServerConnection
from mcp_hub.mcp.transports.factory import ClientFactory, ConnectionTarget


class ConnectionManager:
    def __init__(self, factory: ClientFactory, *, connect_timeout_seconds: float, default_max_concurrency: int) -> None:
        self.factory = factory
        self._connect_timeout = connect_timeout_seconds
        self._default_max_concurrency = default_max_concurrency
        self._connections: dict[UUID, ServerConnection] = {}
        self._locks: dict[UUID, asyncio.Lock] = {}

    def get(self, organization_id: UUID, server_id: UUID) -> ServerConnection | None:
        connection = self._connections.get(server_id)
        if connection is None or connection.target.organization_id != organization_id:
            return None
        return connection

    async def connect(self, target: ConnectionTarget) -> ServerConnection:
        lock = self._locks.setdefault(target.server_id, asyncio.Lock())
        async with lock:
            connection = self._connections.get(target.server_id)
            if connection is not None and connection.is_usable:
                return connection
            if connection is not None:
                await connection.disconnect()
            connection = ServerConnection(
                target,
                self.factory,
                max_concurrency=target.configuration.max_concurrent_calls or self._default_max_concurrency,
            )
            self._connections[target.server_id] = connection
            await connection.connect(self._connect_timeout)
            return connection

    async def disconnect(self, organization_id: UUID, server_id: UUID) -> None:
        connection = self.get(organization_id, server_id)
        if connection is None:
            return
        lock = self._locks.setdefault(server_id, asyncio.Lock())
        async with lock:
            await connection.disconnect()
            self._connections.pop(server_id, None)

    def active_count(self) -> int:
        return sum(1 for connection in self._connections.values() if connection.is_usable)

    async def close_all(self) -> None:
        await asyncio.gather(
            *(connection.disconnect() for connection in self._connections.values()), return_exceptions=True
        )
        self._connections.clear()
