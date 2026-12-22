# Contributing

## Setup

```bash
uv sync
uv run pre-commit install
```

See the README for the database and Redis variables the full test suite needs.

## Before a pull request

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
```

CI runs the same checks plus migrations, coverage (80% minimum), a dependency audit and an image build.

## Code style

- Small functions with clear names; ruff enforces complexity and size limits.
- Fixed values live in `core/constants.py`; deployment values in `Settings`.
- Business logic stays out of the MCP SDK layer (`integrations/` has no MCP imports).
- Security decisions are explicit and tested, including the failure path.
- Architectural changes come with an ADR in `docs/adr/`.

## Commits

Conventional commits: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`.
