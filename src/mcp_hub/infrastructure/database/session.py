"""Database engine and tenant-scoped sessions.

Every unit of work runs in a transaction that first sets
``app.current_organization``. Row security policies compare each row's
``organization_id`` with that setting, so a missing filter in application
code still cannot read or write another tenant's rows.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from mcp_hub.core.exceptions import DependencyUnavailableError

TENANT_SETTING = "app.current_organization"


class Database:
    def __init__(self, url: str, *, pool_size: int = 10) -> None:
        self.engine: AsyncEngine = create_async_engine(url, pool_size=pool_size, pool_pre_ping=True)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def tenant_session(self, organization_id: UUID) -> AsyncIterator[AsyncSession]:
        """A transaction bound to one organization. Commits on success, rolls back on error."""
        try:
            session = self._sessions()
        except OSError as exc:
            raise DependencyUnavailableError("database unavailable") from exc
        async with session:
            try:
                async with session.begin():
                    await session.execute(
                        text("SELECT set_config(:name, :value, true)"),
                        {"name": TENANT_SETTING, "value": str(organization_id)},
                    )
                    yield session
            except (OSError, ConnectionError) as exc:
                raise DependencyUnavailableError("database unavailable") from exc

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    async def dispose(self) -> None:
        await self.engine.dispose()
