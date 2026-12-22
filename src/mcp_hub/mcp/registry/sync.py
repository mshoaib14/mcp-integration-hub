"""Compares a server's current tool listing with what the registry already holds.

Pure logic: the caller loads the stored tools and applies the plan.
"""

from dataclasses import dataclass, field

from mcp_hub.domain.servers.models import ServerConfiguration
from mcp_hub.domain.tools.models import DiscoveredTool, PermissionLevel, schema_fingerprint
from mcp_hub.mcp.registry.schema_validation import check_schema


@dataclass(frozen=True)
class StoredTool:
    name: str
    schema_fingerprint: str
    available: bool


@dataclass
class SyncPlan:
    added: list[DiscoveredTool] = field(default_factory=list)
    changed: list[DiscoveredTool] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    restored: list[DiscoveredTool] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)


def classify_permission(tool_name: str, configuration: ServerConfiguration) -> PermissionLevel:
    """The operator's classification, or WRITE when the operator has not classified the tool."""
    return configuration.tool_permissions.get(tool_name, PermissionLevel.WRITE)


def plan_sync(discovered: list[DiscoveredTool], stored: list[StoredTool]) -> SyncPlan:
    plan = SyncPlan()
    stored_by_name = {tool.name: tool for tool in stored}
    seen: set[str] = set()
    for tool in discovered:
        if tool.name in seen:
            plan.rejected[tool.name] = "duplicate tool name in listing"
            continue
        seen.add(tool.name)
        if not check_schema(tool.input_schema):
            plan.rejected[tool.name] = "invalid input schema"
            continue
        existing = stored_by_name.get(tool.name)
        if existing is None:
            plan.added.append(tool)
        elif existing.schema_fingerprint != schema_fingerprint(tool):
            plan.changed.append(tool)
        elif not existing.available:
            plan.restored.append(tool)
        else:
            plan.unchanged.append(tool.name)
    plan.removed = [tool.name for tool in stored if tool.available and tool.name not in seen]
    return plan
