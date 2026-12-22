import uuid

import httpx
import pytest
from pydantic import SecretStr

from mcp_hub.integrations.base import IntegrationError, TenantAccessError, TenantBinding, TenantBindings, TenantContext
from mcp_hub.integrations.github.adapter import GitHubAdapter

ORGANIZATION = uuid.uuid4()
TENANT = TenantContext(ORGANIZATION)
TOKEN = "ghp_" + "c" * 36
REPOSITORY = {
    "name": "hub",
    "full_name": "acme/hub",
    "private": False,
    "html_url": "https://github.com/acme/hub",
    "clone_url": f"https://x-access-token:{TOKEN}@github.com/acme/hub.git",
    "owner": {"login": "acme"},
}


def adapter(handler: httpx.MockTransport) -> GitHubAdapter:
    bindings = TenantBindings(organizations={ORGANIZATION: TenantBinding(github_owners=["acme"])})
    return GitHubAdapter(
        api_url="https://api.github.test", token=SecretStr(TOKEN), bindings=bindings, transport=handler
    )


async def test_only_declared_fields_are_returned() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=REPOSITORY)

    repository = await adapter(httpx.MockTransport(handle)).get_repository(TENANT, "acme", "hub")
    assert repository.full_name == "acme/hub"
    assert TOKEN not in repository.model_dump_json()
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"


async def test_owner_outside_the_tenant_is_refused_before_any_request() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent")

    with pytest.raises(TenantAccessError):
        await adapter(httpx.MockTransport(handle)).list_repositories(TENANT, "someone-else", 10)


async def test_unknown_organization_is_refused() -> None:
    with pytest.raises(TenantAccessError):
        await adapter(httpx.MockTransport(lambda _: httpx.Response(200))).get_repository(
            TenantContext(uuid.uuid4()), "acme", "hub"
        )


@pytest.mark.parametrize("name", ["../../orgs", "acme/hub", "a b", ""])
async def test_path_injection_is_refused(name: str) -> None:
    with pytest.raises(IntegrationError):
        await adapter(httpx.MockTransport(lambda _: httpx.Response(200))).get_repository(TENANT, "acme", name)


async def test_rate_limit_is_reported() -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    with pytest.raises(IntegrationError, match="rate limit"):
        await adapter(httpx.MockTransport(handle)).get_repository(TENANT, "acme", "hub")


async def test_pull_requests_are_dropped_from_issues() -> None:
    issues = [
        {"number": 1, "title": "bug", "state": "open", "html_url": "u"},
        {"number": 2, "title": "pr", "state": "open", "html_url": "u", "pull_request": {}},
    ]
    result = await adapter(httpx.MockTransport(lambda _: httpx.Response(200, json=issues))).list_issues(
        TENANT, "acme", "hub", "open", 10
    )
    assert [issue.number for issue in result] == [1]
