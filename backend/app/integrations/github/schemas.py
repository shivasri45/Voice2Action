"""Pydantic schemas for GitHub REST tools."""

import re

from pydantic import BaseModel, ConfigDict, Field

_GITHUB_IDENT_PATTERN = r"^[a-zA-Z0-9._-]{1,100}$"
GITHUB_IDENT_RE = re.compile(_GITHUB_IDENT_PATTERN)


class GitHubListRepositoriesInput(BaseModel):
    """Input schema for github.list_repositories."""

    model_config = ConfigDict(extra="forbid")

    owner: str | None = Field(default=None, pattern=_GITHUB_IDENT_PATTERN)
    limit: int = Field(default=20, ge=1, le=100)


class GitHubRepositoryItem(BaseModel):
    """Normalized repository summary."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    name: str
    full_name: str
    private: bool
    html_url: str


class GitHubListRepositoriesOutput(BaseModel):
    """Output schema for github.list_repositories."""

    model_config = ConfigDict(extra="forbid")

    repositories: list[GitHubRepositoryItem]
    count: int
    truncated: bool


class GitHubListOpenIssuesInput(BaseModel):
    """Input schema for github.list_open_issues."""

    model_config = ConfigDict(extra="forbid")

    owner: str = Field(..., pattern=_GITHUB_IDENT_PATTERN)
    repository: str = Field(..., pattern=_GITHUB_IDENT_PATTERN)
    limit: int = Field(default=50, ge=1, le=100)


class GitHubIssueItem(BaseModel):
    """Normalized GitHub issue summary (excluding pull requests)."""

    model_config = ConfigDict(extra="forbid")

    number: int
    title: str
    state: str
    html_url: str


class GitHubListOpenIssuesOutput(BaseModel):
    """Output schema for github.list_open_issues."""

    model_config = ConfigDict(extra="forbid")

    repository: str
    count: int
    issues: list[GitHubIssueItem]
    truncated: bool
