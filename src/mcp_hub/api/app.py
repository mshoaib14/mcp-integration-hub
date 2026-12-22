"""FastAPI application factory."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from mcp_hub.api.errors import install_error_handlers
from mcp_hub.api.middleware import correlation_id_middleware
from mcp_hub.api.v1.dependencies import Services
from mcp_hub.api.v1.routes import approvals, audit, executions, policies, servers, tools
from mcp_hub.application.bootstrap import build_hub, close_hub
from mcp_hub.application.context import HubContext
from mcp_hub.core.config import Settings, get_settings
from mcp_hub.core.logging import configure_logging
from mcp_hub.infrastructure.telemetry.setup import configure_telemetry

API_PREFIX = "/api/v1"
ROUTERS = (servers.router, tools.router, executions.router, approvals.router, policies.router, audit.router)


def create_app(settings: Settings | None = None, hub_factory: Callable[[Settings], HubContext] = build_hub) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(config.log_level)
        configure_telemetry(config.service_name, config.otel_exporter_endpoint)
        hub = hub_factory(config)
        app.state.services = Services.build(hub)
        yield
        await close_hub(hub)

    app = FastAPI(title="MCP Integration Hub", version="0.1.0", lifespan=lifespan)
    app.middleware("http")(correlation_id_middleware)
    install_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router, prefix=API_PREFIX)
    app.add_api_route("/healthz", _live, methods=["GET"], tags=["health"])
    app.add_api_route("/readyz", _ready, methods=["GET"], tags=["health"])
    return app


async def _live() -> dict[str, str]:
    return {"status": "ok"}


async def _ready(request: Request) -> JSONResponse:
    services: Services = request.app.state.services
    database_ready = await services.hub.database.ping()
    body = {"status": "ok" if database_ready else "unavailable", "database": database_ready}
    return JSONResponse(body, status_code=200 if database_ready else 503)
