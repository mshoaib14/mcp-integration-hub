"""Create the sample organizations. Runs as the schema owner after migrations.

Organizations are an operator concern: the runtime role cannot create them.
The ids match ``config/tenants.example.json`` and ``config/dev-idp-clients.json``.
"""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

SAMPLE_ORGANIZATIONS = {
    "11111111-1111-4111-8111-111111111111": "Acme",
    "22222222-2222-4222-8222-222222222222": "Globex",
}

INSERT_ORGANIZATION = text(
    "INSERT INTO organizations (id, name, status) VALUES (:id, :name, 'active') ON CONFLICT (id) DO NOTHING"
)
SET_ORGANIZATION = text("SELECT set_config('app.current_organization', :id, true)")


async def seed(database_url: str) -> None:
    engine = create_async_engine(database_url)
    for organization_id, name in SAMPLE_ORGANIZATIONS.items():
        async with engine.begin() as connection:
            await connection.execute(SET_ORGANIZATION, {"id": organization_id})
            await connection.execute(INSERT_ORGANIZATION, {"id": organization_id, "name": name})
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed(os.environ["MCP_HUB_MIGRATION_DATABASE_URL"]))
