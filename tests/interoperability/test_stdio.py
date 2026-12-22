import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

ORGANIZATION = "11111111-1111-4111-8111-111111111111"


async def test_github_server_over_stdio(tmp_path: Path) -> None:
    tenants = tmp_path / "tenants.json"
    tenants.write_text(f'{{"organizations": {{"{ORGANIZATION}": {{"github_owners": ["acme"]}}}}}}')
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_hub.mcp.server.cli", "--transport", "stdio", "--integration", "github"],
        env={"MCP_SERVER_STDIO_ORGANIZATION_ID": ORGANIZATION, "MCP_SERVER_TENANTS_FILE": str(tenants)},
    )
    async with Client(parameters) as client:
        tools = await client.list_tools()
        assert len(tools.tools) == 5
        assert all(tool.output_schema for tool in tools.tools)
        denied = await client.call_tool("get_repository", {"owner": "outsider", "repo": "x"})
        assert denied.is_error
        prompts = await client.list_prompts()
        assert [prompt.name for prompt in prompts.prompts] == ["triage_open_issues"]


async def test_unknown_tool_fails_safely_over_stdio(tmp_path: Path) -> None:
    tenants = tmp_path / "tenants.json"
    tenants.write_text('{"organizations": {}}')
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_hub.mcp.server.cli", "--transport", "stdio", "--integration", "github"],
        env={"MCP_SERVER_STDIO_ORGANIZATION_ID": ORGANIZATION, "MCP_SERVER_TENANTS_FILE": str(tenants)},
    )
    async with Client(parameters) as client:
        result = await client.call_tool("delete_everything", {})
        assert result.is_error
