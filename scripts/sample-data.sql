-- Sample data for the compose stack; runs after init-db.sql on an empty database.
--
-- 1. The migration role owns the database, so migrations run without a superuser.
-- 2. Each sample organization gets its own schema of sample data for the PostgreSQL
--    integration; the read-only reader role can see these schemas and nothing else.

ALTER DATABASE mcp_hub OWNER TO mcp_hub_owner;
ALTER SCHEMA public OWNER TO mcp_hub_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA tenant_acme;
CREATE TABLE tenant_acme.customers (id int PRIMARY KEY, name text NOT NULL, country text NOT NULL);
CREATE TABLE tenant_acme.orders (
  id int PRIMARY KEY,
  customer_id int NOT NULL REFERENCES tenant_acme.customers (id),
  total numeric(10, 2) NOT NULL,
  placed_at date NOT NULL
);
INSERT INTO tenant_acme.customers VALUES (1, 'Northwind', 'DE'), (2, 'Contoso', 'US'), (3, 'Fabrikam', 'PK');
INSERT INTO tenant_acme.orders
SELECT g, 1 + g % 3, round((g * 37.5)::numeric, 2), date '2026-01-01' + g
FROM generate_series(1, 60) AS g;

CREATE SCHEMA tenant_globex;
CREATE TABLE tenant_globex.invoices (id int PRIMARY KEY, amount numeric(10, 2) NOT NULL, status text NOT NULL);
INSERT INTO tenant_globex.invoices VALUES (1, 1200.00, 'paid'), (2, 340.50, 'open');

GRANT USAGE ON SCHEMA tenant_acme, tenant_globex TO mcp_hub_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA tenant_acme, tenant_globex TO mcp_hub_reader;
