from mcp_hub.domain.servers.models import ServerConfiguration
from mcp_hub.domain.tools.models import DiscoveredTool, PermissionLevel, schema_fingerprint
from mcp_hub.mcp.registry.sync import StoredTool, classify_permission, plan_sync


def tool(name: str, required: list[str] | None = None) -> DiscoveredTool:
    schema = {"type": "object", "properties": {"q": {"type": "string"}}, "required": required or []}
    return DiscoveredTool(name=name, input_schema=schema)


def test_plan_detects_added_changed_removed_and_restored() -> None:
    same = tool("same")
    stored = [
        StoredTool("same", schema_fingerprint(same), True),
        StoredTool("changed", schema_fingerprint(tool("changed")), True),
        StoredTool("gone", "sha256:x", True),
        StoredTool("back", schema_fingerprint(tool("back")), False),
    ]
    plan = plan_sync([same, tool("changed", ["q"]), tool("new"), tool("back")], stored)
    assert [t.name for t in plan.added] == ["new"]
    assert [t.name for t in plan.changed] == ["changed"]
    assert [t.name for t in plan.restored] == ["back"]
    assert plan.removed == ["gone"]
    assert plan.unchanged == ["same"]


def test_duplicates_and_invalid_schemas_are_rejected() -> None:
    broken = DiscoveredTool(name="broken", input_schema={"type": "not-a-type"})
    plan = plan_sync([tool("a"), tool("a"), broken], [])
    assert plan.rejected == {"a": "duplicate tool name in listing", "broken": "invalid input schema"}


def test_unclassified_tools_default_to_write() -> None:
    configuration = ServerConfiguration(tool_permissions={"list": PermissionLevel.READ_ONLY})
    assert classify_permission("list", configuration) is PermissionLevel.READ_ONLY
    assert classify_permission("anything_else", configuration) is PermissionLevel.WRITE
