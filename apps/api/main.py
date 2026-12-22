"""ASGI entry point: ``uvicorn apps.api.main:app``."""

from mcp_hub.api.app import create_app

app = create_app()
