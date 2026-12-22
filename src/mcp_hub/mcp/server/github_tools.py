"""Exposes the GitHub adapter as MCP tools and a resource."""

from typing import Literal

from mcp.server.mcpserver import MCPServer

from mcp_hub.core.constants import GITHUB
from mcp_hub.integrations.github.adapter import GitHubAdapter
from mcp_hub.integrations.github.models import Issue, PullRequest, Repository
from mcp_hub.mcp.server.annotations import READ_ONLY, WRITE
from mcp_hub.mcp.server.context import TenantResolver
from mcp_hub.mcp.server.errors import call_adapter

IssueState = Literal["open", "closed", "all"]


def register_github_tools(server: MCPServer, adapter: GitHubAdapter, tenant: TenantResolver) -> None:
    @server.tool(annotations=READ_ONLY)
    async def list_repositories(owner: str, limit: int = GITHUB.default_page_size) -> list[Repository]:
        """List repositories of a GitHub owner that your organization may access."""
        return await call_adapter(adapter.list_repositories(tenant(), owner, limit))

    @server.tool(annotations=READ_ONLY)
    async def get_repository(owner: str, repo: str) -> Repository:
        """Get one repository."""
        return await call_adapter(adapter.get_repository(tenant(), owner, repo))

    @server.tool(annotations=READ_ONLY)
    async def list_issues(
        owner: str, repo: str, state: IssueState = "open", limit: int = GITHUB.default_page_size
    ) -> list[Issue]:
        """List issues of a repository (pull requests excluded)."""
        return await call_adapter(adapter.list_issues(tenant(), owner, repo, state, limit))

    @server.tool(annotations=READ_ONLY)
    async def get_pull_request(owner: str, repo: str, number: int) -> PullRequest:
        """Get one pull request by number."""
        return await call_adapter(adapter.get_pull_request(tenant(), owner, repo, number))

    @server.tool(annotations=WRITE)
    async def create_issue(owner: str, repo: str, title: str, body: str = "") -> Issue:
        """Open a new issue. A write operation: the hub's policy may require approval."""
        return await call_adapter(adapter.create_issue(tenant(), owner, repo, title, body))

    @server.resource("github://repos/{owner}/{repo}", mime_type="application/json")
    async def repository_resource(owner: str, repo: str) -> Repository:
        """A repository as a readable resource."""
        return await call_adapter(adapter.get_repository(tenant(), owner, repo))
