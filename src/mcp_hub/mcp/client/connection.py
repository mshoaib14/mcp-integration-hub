"""One live connection to one MCP server.

The SDK ``Client`` is an async context manager whose task groups must be
entered and exited by the same task. Each connection therefore owns a
long-lived runner task that opens the client and holds it until asked to stop;
request handlers only borrow the open client to send calls.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import anyio
import httpx2
from mcp import Client
from mcp.client.oauth import AuthorizationRequiredError
from mcp.shared.exceptions import ConnectionClosedError, MCPError
from mcp_types import CallToolResult

from mcp_hub.core.exceptions import ConnectionFailedError, HubError, ProtocolError, UnsafeTargetError
from mcp_hub.domain.servers.models import CONNECTION_TRANSITIONS, ConnectionState
from mcp_hub.domain.tools.models import DiscoveredTool
from mcp_hub.mcp.transports.factory import AUTH_REJECTION_STATUSES, ClientFactory, ConnectionTarget, ResponseObserver

logger = logging.getLogger(__name__)

FAILURES_BEFORE_FAILED = 3
USABLE_STATES = frozenset({ConnectionState.CONNECTED, ConnectionState.DEGRADED})
MAX_TOOL_PAGES = 50


def _leaf_exceptions(error: BaseException) -> list[BaseException]:
    if isinstance(error, BaseExceptionGroup):
        return [leaf for inner in error.exceptions for leaf in _leaf_exceptions(inner)]
    return [error]


def _is_auth_rejection(error: BaseException) -> bool:
    if isinstance(error, AuthorizationRequiredError):
        return True
    return isinstance(error, httpx2.HTTPStatusError) and error.response.status_code in AUTH_REJECTION_STATUSES


# First matching row wins. Each row: exception types, resulting state, caller-safe message.
_CONNECT_ERRORS: tuple[tuple[tuple[type[BaseException], ...], ConnectionState, str], ...] = (
    ((httpx2.TimeoutException, TimeoutError), ConnectionState.FAILED, "connection timed out"),
    ((httpx2.HTTPError, OSError), ConnectionState.FAILED, "server unavailable"),
)


def _classify_leaf(leaf: BaseException) -> tuple[ConnectionState, HubError] | None:
    if _is_auth_rejection(leaf):
        return ConnectionState.AUTH_REQUIRED, ConnectionFailedError("server rejected the credentials")
    if isinstance(leaf, UnsafeTargetError):
        return ConnectionState.FAILED, leaf
    if isinstance(leaf, MCPError):
        return ConnectionState.FAILED, ProtocolError(f"protocol error during connect: {leaf.message}")
    for error_types, state, message in _CONNECT_ERRORS:
        if isinstance(leaf, error_types):
            return state, ConnectionFailedError(message)
    return None


def classify_connect_error(error: BaseException) -> tuple[ConnectionState, HubError]:
    """Map an exception raised while opening a client to a state and a caller-safe error."""
    for leaf in _leaf_exceptions(error):
        classified = _classify_leaf(leaf)
        if classified is not None:
            return classified
    return ConnectionState.FAILED, ConnectionFailedError("connection failed")


class ServerConnection:
    def __init__(self, target: ConnectionTarget, factory: ClientFactory, *, max_concurrency: int) -> None:
        self.target = target
        self._factory = factory
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._state = ConnectionState.DISCONNECTED
        self._client: Client | None = None
        self._runner: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._observer = ResponseObserver()
        self._consecutive_failures = 0
        self.last_error: str | None = None
        self.connected_at: datetime | None = None

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def is_usable(self) -> bool:
        return self._state in USABLE_STATES and self._client is not None

    def _move(self, target: ConnectionState) -> None:
        if target is self._state:
            return
        self._state = CONNECTION_TRANSITIONS.ensure(self._state, target)
        logger.info(
            "connection state changed",
            extra={"server_id": str(self.target.server_id), "state": target.value},
        )

    async def connect(self, timeout_seconds: float) -> None:
        if self.is_usable:
            return
        self._move(ConnectionState.CONNECTING)
        self._stop = asyncio.Event()
        self._observer = ResponseObserver()
        ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._runner = asyncio.create_task(self._run(ready), name=f"mcp-connection-{self.target.slug}")
        try:
            await asyncio.wait_for(asyncio.shield(ready), timeout_seconds)
        except TimeoutError:
            await self._stop_runner()
            self.last_error = "connection timed out"
            self._move(ConnectionState.FAILED)
            raise ConnectionFailedError("connection timed out") from None
        except Exception as exc:
            await self._stop_runner()
            state, error = classify_connect_error(exc)
            if self._observer.auth_rejected:
                state, error = ConnectionState.AUTH_REQUIRED, ConnectionFailedError("server rejected the credentials")
            self.last_error = error.message
            self._move(state)
            raise error from None
        self._consecutive_failures = 0
        self.last_error = None
        self.connected_at = datetime.now(UTC)
        self._move(ConnectionState.CONNECTED)

    async def _run(self, ready: asyncio.Future[None]) -> None:
        try:
            async with self._factory.open(self.target, self._observer) as client:
                self._client = client
                ready.set_result(None)
                await self._stop.wait()
        except asyncio.CancelledError:
            if not ready.done():
                ready.cancel()
            raise
        except BaseException as exc:  # the runner must report every failure, not die silently
            if not ready.done():
                ready.set_exception(exc)
            elif self._state in USABLE_STATES:
                _, error = classify_connect_error(exc)
                self.last_error = f"server connection ended: {error.message}"
                self._move(ConnectionState.FAILED)
        finally:
            self._client = None

    async def _stop_runner(self) -> None:
        self._stop.set()
        if self._runner is None:
            return
        try:
            await asyncio.wait_for(asyncio.shield(self._runner), 5)
        except TimeoutError:
            self._runner.cancel()
        except BaseException:  # noqa: S110 - the runner has already recorded why it ended
            pass
        self._runner = None

    async def disconnect(self) -> None:
        if self._state is ConnectionState.DISCONNECTED:
            return
        self._move(ConnectionState.DISCONNECTING)
        await self._stop_runner()
        self.connected_at = None
        self._move(ConnectionState.DISCONNECTED)

    def _client_or_raise(self) -> Client:
        if not self.is_usable or self._client is None:
            raise ConnectionFailedError(f"server '{self.target.slug}' is {self._state.value}")
        return self._client

    def record_success(self) -> None:
        self._consecutive_failures = 0
        if self._state is ConnectionState.DEGRADED:
            self._move(ConnectionState.CONNECTED)

    def record_failure(self, reason: str) -> None:
        self._consecutive_failures += 1
        self.last_error = reason
        if self._state is ConnectionState.CONNECTED:
            self._move(ConnectionState.DEGRADED)
        if self._consecutive_failures >= FAILURES_BEFORE_FAILED and self._state is ConnectionState.DEGRADED:
            self._move(ConnectionState.FAILED)

    async def list_tools(self, timeout_seconds: float) -> list[DiscoveredTool]:
        client = self._client_or_raise()
        tools: list[DiscoveredTool] = []
        cursor: str | None = None
        with anyio.fail_after(timeout_seconds):
            for _ in range(MAX_TOOL_PAGES):
                page = await client.list_tools(cursor=cursor, cache_mode="refresh")
                tools.extend(
                    DiscoveredTool(
                        name=tool.name,
                        description=tool.description,
                        input_schema=tool.input_schema,
                        output_schema=tool.output_schema,
                        annotations=tool.annotations.model_dump(exclude_none=True) if tool.annotations else None,
                    )
                    for tool in page.tools
                )
                cursor = page.next_cursor
                if cursor is None:
                    break
        return tools

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float,
        meta: dict[str, Any] | None = None,
    ) -> CallToolResult:
        """Send one ``tools/call``. Raises ``ConnectionClosedError``/``TimeoutError`` when the outcome is unknown."""
        client = self._client_or_raise()
        async with self._semaphore:
            try:
                with anyio.fail_after(timeout_seconds):
                    result = await client.call_tool(
                        name,
                        arguments,
                        read_timeout_seconds=timeout_seconds,
                        meta=meta,  # type: ignore[arg-type]
                    )
            except (ConnectionClosedError, httpx2.HTTPError) as exc:
                self.record_failure("connection lost during a call")
                raise ConnectionClosedError(-32000, "connection lost during a call") from exc
        self.record_success()
        return result

    def health(self) -> dict[str, Any]:
        return {
            "state": self._state.value,
            "last_error": self.last_error,
            "connected_at": self.connected_at.isoformat() if self.connected_at else None,
            "consecutive_failures": self._consecutive_failures,
        }
