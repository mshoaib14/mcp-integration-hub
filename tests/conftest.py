import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from mcp_hub.infrastructure.database.session import Database

APP_DATABASE_URL = os.environ.get("MCP_HUB_TEST_DATABASE_URL")
OWNER_DATABASE_URL = os.environ.get("MCP_HUB_TEST_OWNER_DATABASE_URL")
READER_DATABASE_URL = os.environ.get("MCP_HUB_TEST_READER_DATABASE_URL")


def _require_database() -> None:
    if not (APP_DATABASE_URL and OWNER_DATABASE_URL):
        pytest.skip("set MCP_HUB_TEST_DATABASE_URL and MCP_HUB_TEST_OWNER_DATABASE_URL")


@pytest.fixture(scope="session")
async def owner_engine() -> AsyncIterator[AsyncEngine]:
    _require_database()
    assert OWNER_DATABASE_URL is not None
    engine = create_async_engine(OWNER_DATABASE_URL)
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[Database]:
    _require_database()
    assert APP_DATABASE_URL is not None
    db = Database(APP_DATABASE_URL)
    yield db
    await db.dispose()


async def create_organization(owner_engine: AsyncEngine, name: str = "test org") -> uuid.UUID:
    """Organizations are created by the operator role, outside the app's reach."""
    organization_id = uuid.uuid4()
    async with owner_engine.begin() as connection:
        await connection.execute(
            text("SELECT set_config('app.current_organization', :id, true)"), {"id": str(organization_id)}
        )
        await connection.execute(
            text("INSERT INTO organizations (id, name, status) VALUES (:id, :name, 'active')"),
            {"id": organization_id, "name": name},
        )
    return organization_id


@pytest.fixture
async def organization(owner_engine: AsyncEngine) -> uuid.UUID:
    return await create_organization(owner_engine, "acme")


@pytest.fixture
async def other_organization(owner_engine: AsyncEngine) -> uuid.UUID:
    return await create_organization(owner_engine, "globex")
