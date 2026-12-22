"""GitHub integration through the REST API.

Each organization reaches only the GitHub owners bound to it. Responses are
reduced to the fields of the models in ``models.py`` so nothing the
API returns (including URLs with tokens) leaks to the caller unfiltered.
"""

import re
from typing import Any

import httpx
from pydantic import SecretStr

from mcp_hub.core.constants import GITHUB, GitHubSettings
from mcp_hub.integrations.base import IntegrationError, TenantAccessError, TenantBindings, TenantContext
from mcp_hub.integrations.github.models import Issue, PullRequest, Repository

RATE_LIMIT_HEADER = "x-ratelimit-remaining"
RATE_LIMIT_STATUSES = frozenset({403, 429})
ISSUE_STATES = frozenset({"open", "closed", "all"})


class GitHubAdapter:
    def __init__(
        self,
        *,
        api_url: str,
        token: SecretStr | None,
        bindings: TenantBindings,
        transport: httpx.AsyncBaseTransport | None = None,
        settings: GitHubSettings = GITHUB,
    ) -> None:
        self._settings = settings
        self._bindings = bindings
        self._name_pattern = re.compile(self._settings.name_pattern)
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": self._settings.api_version}
        if token is not None and token.get_secret_value():
            headers["Authorization"] = f"Bearer {token.get_secret_value()}"
        self._http = httpx.AsyncClient(
            base_url=api_url,
            headers=headers,
            timeout=self._settings.request_timeout_seconds,
            transport=transport,
            follow_redirects=False,
        )

    async def close(self) -> None:
        await self._http.aclose()

    def _check_name(self, value: str, label: str) -> str:
        if not self._name_pattern.fullmatch(value):
            raise IntegrationError(f"{label} is not a valid GitHub name")
        return value

    def _check_owner(self, tenant: TenantContext, owner: str) -> str:
        self._check_name(owner, "owner")
        allowed = {name.lower() for name in self._bindings.for_tenant(tenant).github_owners}
        if owner.lower() not in allowed:
            raise TenantAccessError(f"owner '{owner}' is not available to this organization")
        return owner

    def _repo_path(self, tenant: TenantContext, owner: str, repo: str) -> str:
        owner = self._check_owner(tenant, owner)
        repo = self._check_name(repo, "repository")
        return f"/repos/{owner}/{repo}"

    def _page_size(self, limit: int) -> int:
        return max(1, min(limit, self._settings.max_page_size))

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise IntegrationError("GitHub could not be reached") from exc
        _raise_for_status(response, self._settings.status_messages)
        return response.json()

    async def list_repositories(self, tenant: TenantContext, owner: str, limit: int) -> list[Repository]:
        owner = self._check_owner(tenant, owner)
        params = {"per_page": self._page_size(limit), "sort": "updated"}
        repositories = await self._request("GET", f"/users/{owner}/repos", params=params)
        return [Repository.model_validate(item) for item in repositories]

    async def get_repository(self, tenant: TenantContext, owner: str, repo: str) -> Repository:
        payload = await self._request("GET", self._repo_path(tenant, owner, repo))
        return Repository.model_validate(payload)

    async def list_issues(self, tenant: TenantContext, owner: str, repo: str, state: str, limit: int) -> list[Issue]:
        path = self._repo_path(tenant, owner, repo)
        if state not in ISSUE_STATES:
            raise IntegrationError("state must be open, closed or all")
        params = {"state": state, "per_page": self._page_size(limit)}
        issues = await self._request("GET", f"{path}/issues", params=params)
        # The issues endpoint also returns pull requests; keep issues only.
        return [Issue.model_validate(item) for item in issues if "pull_request" not in item]

    async def get_pull_request(self, tenant: TenantContext, owner: str, repo: str, number: int) -> PullRequest:
        path = self._repo_path(tenant, owner, repo)
        payload = await self._request("GET", f"{path}/pulls/{number}")
        return PullRequest.model_validate(payload)

    async def create_issue(self, tenant: TenantContext, owner: str, repo: str, title: str, body: str) -> Issue:
        path = self._repo_path(tenant, owner, repo)
        payload = await self._request("POST", f"{path}/issues", json={"title": title, "body": body})
        return Issue.model_validate(payload)


def _raise_for_status(response: httpx.Response, messages: dict[str, str]) -> None:
    if response.is_success:
        return
    if response.status_code in RATE_LIMIT_STATUSES and response.headers.get(RATE_LIMIT_HEADER) == "0":
        raise IntegrationError(messages["rate_limited"])
    raise IntegrationError(messages.get(str(response.status_code), messages["other"]))
