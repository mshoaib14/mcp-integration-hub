"""The GitHub fields the hub returns. Anything else in an API response is dropped."""

from pydantic import BaseModel, ConfigDict


class _GitHubRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Repository(_GitHubRecord):
    name: str
    full_name: str
    private: bool
    description: str | None = None
    default_branch: str | None = None
    html_url: str
    updated_at: str | None = None


class Issue(_GitHubRecord):
    number: int
    title: str
    state: str
    html_url: str
    created_at: str | None = None
    updated_at: str | None = None


class PullRequest(Issue):
    draft: bool | None = None
    merged: bool | None = None
