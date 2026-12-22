"""Command line entry point: ``mcp-hub-server --transport stdio|http``."""

import argparse
import asyncio

import uvicorn

from mcp_hub.core.logging import configure_logging
from mcp_hub.integrations.base import TenantBindings
from mcp_hub.mcp.server.app import build_server, http_app
from mcp_hub.mcp.server.settings import IntegrationServerSettings


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run an MCP Integration Hub integration server.")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--integration", choices=["github", "postgres"])
    return parser.parse_args()


def main() -> None:
    arguments = _arguments()
    settings = IntegrationServerSettings()
    if arguments.integration:
        settings = settings.model_copy(update={"integration": arguments.integration})
    bindings = TenantBindings.from_file(settings.tenants_file)
    server = build_server(settings, mode=arguments.transport, bindings=bindings)
    if arguments.transport == "stdio":
        # STDIO uses stdout for protocol messages; logs go to stderr only.
        asyncio.run(server.run_stdio_async())
        return
    configure_logging(settings.log_level)
    uvicorn.run(http_app(server, settings), host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
