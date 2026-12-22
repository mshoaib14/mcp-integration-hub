"""Tools discovered from MCP servers, as the hub tracks them."""

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class PermissionLevel(StrEnum):
    READ_ONLY = "READ_ONLY"
    WRITE = "WRITE"
    ADMIN = "ADMIN"

    @property
    def rank(self) -> int:
        return _PERMISSION_RANK[self]

    @property
    def is_write(self) -> bool:
        return self is not PermissionLevel.READ_ONLY


_PERMISSION_RANK = {PermissionLevel.READ_ONLY: 0, PermissionLevel.WRITE: 1, PermissionLevel.ADMIN: 2}


class Availability(StrEnum):
    AVAILABLE = "AVAILABLE"
    REMOVED = "REMOVED"


class DiscoveredTool(BaseModel):
    """A tool exactly as one server listed it."""

    name: str
    description: str | None = None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None
    annotations: dict[str, Any] | None = None


class ToolDescriptor(BaseModel):
    id: UUID
    server_id: UUID
    server_slug: str
    name: str
    internal_identifier: str
    description: str | None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    schema_fingerprint: str
    permission_classification: PermissionLevel
    availability: Availability
    discovered_at: datetime
    updated_at: datetime


def internal_identifier(server_slug: str, tool_name: str) -> str:
    """The hub's stable id, ``<server>.<tool>``. The MCP tool name itself is never changed."""
    return f"{server_slug}.{tool_name}"


def schema_fingerprint(tool: DiscoveredTool) -> str:
    """Hash of the parts of a tool that change what a caller may send or receive."""
    canonical = json.dumps(
        {"input": tool.input_schema, "output": tool.output_schema},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
