-- Creates the two database roles the hub uses. Run once per PostgreSQL instance, as a superuser.
--
--   mcp_hub_owner  owns the schema and runs migrations.
--   mcp_hub_app    is the runtime login. It is not a superuser, does not own the tables and
--                  has NOBYPASSRLS, so row security always applies to it.
--
-- Passwords here are for local development only; production passwords come from the secret store.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mcp_hub_owner') THEN
    CREATE ROLE mcp_hub_owner LOGIN PASSWORD 'mcp_hub_owner' NOSUPERUSER NOCREATEROLE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mcp_hub_app') THEN
    CREATE ROLE mcp_hub_app LOGIN PASSWORD 'mcp_hub_app' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mcp_hub_reader') THEN
    -- Used only by the PostgreSQL integration adapter: read-only, no access to hub tables.
    CREATE ROLE mcp_hub_reader LOGIN PASSWORD 'mcp_hub_reader' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;
