"""Tests for GitHub REST client and tools."""

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.github.client import GitHubClient
from app.integrations.github.tools import register_github_tools
from app.tools.context import ToolExecutionContext
from app.tools.registry import ToolRegistry


def _github_registry(
    handler: object, *, token: str = "ghp_test"
) -> tuple[ToolRegistry, Settings, GitHubClient]:
    settings = Settings(
        app_env="test",
        github_token=SecretStr(token),
        integration_max_retries=1,
    )
    client = GitHubClient(settings, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    registry = ToolRegistry()
    register_github_tools(registry, client)
    return registry, settings, client


@pytest.mark.anyio
async def test_github_list_repositories_with_truncation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/user/repos"
        return httpx.Response(
            200,
            headers={"Link": '<https://api.github.com/user/repos?page=2>; rel="next"'},
            json=[
                {
                    "owner": {"login": "octocat"},
                    "name": "hello-world",
                    "full_name": "octocat/hello-world",
                    "private": False,
                    "html_url": "https://github.com/octocat/hello-world",
                }
            ],
        )

    registry, settings, gh = _github_registry(handler)
    ctx = ToolExecutionContext(
        request_id="req-1", authorized_capabilities={"github.repositories.read"}
    )
    try:
        res = await registry.invoke(
            tool_id="github.list_repositories",
            params={"limit": 10},
            context=ctx,
            settings=settings,
        )
    finally:
        await gh.aclose()

    assert res.status == "succeeded"
    assert res.output is not None
    assert res.output["count"] == 1
    assert res.output["truncated"] is True


@pytest.mark.anyio
async def test_github_list_open_issues_excludes_pull_requests() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/octocat/hello-world/issues"
        return httpx.Response(
            200,
            json=[
                {
                    "number": 1,
                    "title": "Real issue",
                    "state": "open",
                    "html_url": "https://github.com/octocat/hello-world/issues/1",
                },
                {
                    "number": 2,
                    "title": "Pull request disguised as issue",
                    "state": "open",
                    "html_url": "https://github.com/octocat/hello-world/pull/2",
                    "pull_request": {
                        "url": "https://api.github.com/repos/octocat/hello-world/pulls/2"
                    },
                },
            ],
        )

    registry, settings, gh = _github_registry(handler)
    ctx = ToolExecutionContext(
        request_id="req-1", authorized_capabilities={"github.issues.read"}
    )
    try:
        res = await registry.invoke(
            tool_id="github.list_open_issues",
            params={"owner": "octocat", "repository": "hello-world"},
            context=ctx,
            settings=settings,
        )
    finally:
        await gh.aclose()

    assert res.status == "succeeded"
    assert res.output is not None
    assert res.output["count"] == 1
    assert res.output["issues"][0]["number"] == 1
    assert res.output["truncated"] is False


@pytest.mark.anyio
async def test_github_error_handling_auth_404_rate_limit() -> None:
    status_to_return = 401

    def handler(_request: httpx.Request) -> httpx.Response:
        if status_to_return == 403:
            return httpx.Response(403, headers={"X-RateLimit-Remaining": "0"})
        return httpx.Response(status_to_return, json={"message": "error"})

    registry, settings, gh = _github_registry(handler)
    ctx = ToolExecutionContext(
        request_id="req-1", authorized_capabilities={"github.issues.read"}
    )
    try:
        for code, expected_err in [
            (401, "github_auth_failed"),
            (404, "github_not_found"),
            (403, "github_rate_limited"),
        ]:
            status_to_return = code
            res = await registry.invoke(
                tool_id="github.list_open_issues",
                params={"owner": "octocat", "repository": "private-repo"},
                context=ctx,
                settings=settings,
            )
            assert res.status == "failed"
            assert res.error is not None and res.error.code == expected_err
    finally:
        await gh.aclose()
