"""Integration MCP server entry point: ``python -m apps.mcp_server.main --transport http``."""

from mcp_hub.mcp.server.cli import main

if __name__ == "__main__":
    main()
