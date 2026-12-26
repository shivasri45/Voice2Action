"""Reusable async GitHub REST API client with bounded pagination and retries."""

import asyncio
import random
from typing import Any

import httpx

from app.core.config import Settings
from app.integrations.github.schemas import (
    GITHUB_IDENT_RE,
    GitHubIssueItem,
    GitHubListOpenIssuesOutput,
    GitHubListRepositoriesOutput,
    GitHubRepositoryItem,
)


class GitHubClientError(Exception):
    """Sanitized GitHub provider error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class GitHubClient:
    """Async GitHub REST client using fixed https://api.github.com base URL."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        timeout = httpx.Timeout(
            connect=min(10.0, settings.integration_timeout_seconds),
            read=settings.integration_timeout_seconds,
            write=settings.integration_timeout_seconds,
            pool=5.0,
        )
        self._client = httpx.AsyncClient(
            base_url="https://api.github.com",
            timeout=timeout,
            transport=transport,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "Voice2Action/0.1",
            },
        )

    async def aclose(self) -> None:
        """Close underlying HTTPX connection pool."""
        await self._client.aclose()

    def _auth_headers(self) -> dict[str, str]:
        if self._settings.github_token is None:
            raise GitHubClientError("github_not_configured", "GITHUB_TOKEN is not configured.")
        return {"Authorization": f"Bearer {self._settings.github_token.get_secret_value()}"}

    async def _get_with_retry(
        self, path: str, *, params: dict[str, Any] | None = None
    ) -> tuple[httpx.Response, int]:
        headers = self._auth_headers()
        max_attempts = self._settings.integration_max_retries + 1

        for attempt in range(max_attempts):
            try:
                response = await self._client.get(path, headers=headers, params=params)
            except httpx.TimeoutException as exc:
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.5 * (2**attempt) + random.uniform(0, 0.2))
                    continue
                raise GitHubClientError(
                    "github_timeout", "GitHub API request timed out."
                ) from exc
            except httpx.HTTPError as exc:
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.5 * (2**attempt) + random.uniform(0, 0.2))
                    continue
                raise GitHubClientError(
                    "github_network_error", "Unable to reach GitHub API."
                ) from exc

            if response.status_code == 401:
                raise GitHubClientError(
                    "github_auth_failed", "GitHub credentials were rejected."
                )
            if response.status_code in (403, 429):
                remaining = response.headers.get("X-RateLimit-Remaining")
                if response.status_code == 429 or remaining == "0":
                    raise GitHubClientError(
                        "github_rate_limited", "GitHub API rate limit exceeded."
                    )
                raise GitHubClientError(
                    "github_forbidden",
                    "GitHub token lacks permission for the requested resource.",
                )
            if response.status_code == 404:
                raise GitHubClientError(
                    "github_not_found", "GitHub user or repository was not found."
                )
            if response.status_code >= 500:
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.5 * (2**attempt) + random.uniform(0, 0.2))
                    continue
                raise GitHubClientError(
                    "github_server_error",
                    f"GitHub API returned status {response.status_code}.",
                )
            if response.status_code >= 400:
                raise GitHubClientError(
                    "github_client_error",
                    f"GitHub API returned status {response.status_code}.",
                )

            return response, attempt + 1

        raise GitHubClientError("github_error", "GitHub request failed.")

    async def verify_connection(self) -> tuple[str, int]:
        """Verify token validity via GET /user without modifying any state."""
        response, attempt = await self._get_with_retry("/user")
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("login"), str):
            raise GitHubClientError("github_invalid_response", "Unexpected /user payload.")
        return data["login"], attempt

    async def list_repositories(
        self,
        *,
        owner: str | None = None,
        limit: int = 20,
    ) -> tuple[GitHubListRepositoriesOutput, int, str | None]:
        """List accessible repositories with bounded pagination and truncation flag."""
        if owner is not None:
            if not GITHUB_IDENT_RE.match(owner) or ".." in owner:
                raise GitHubClientError("invalid_owner", "Invalid GitHub owner identifier.")
            path = f"/users/{owner}/repos"
        else:
            path = "/user/repos"

        response, attempt = await self._get_with_retry(
            path, params={"per_page": min(limit, 100), "page": 1, "sort": "updated"}
        )
        raw = response.json()
        if not isinstance(raw, list):
            raise GitHubClientError(
                "github_invalid_response", "GitHub returned non-list repositories payload."
            )

        repos: list[GitHubRepositoryItem] = []
        for item in raw[:limit]:
            if not isinstance(item, dict):
                continue
            owner_obj = item.get("owner") or {}
            owner_login = owner_obj.get("login") if isinstance(owner_obj, dict) else ""
            name = item.get("name")
            full_name = item.get("full_name")
            html_url = item.get("html_url")
            private = item.get("private")
            if (
                isinstance(owner_login, str)
                and isinstance(name, str)
                and isinstance(full_name, str)
                and isinstance(html_url, str)
                and isinstance(private, bool)
            ):
                repos.append(
                    GitHubRepositoryItem(
                        owner=owner_login,
                        name=name,
                        full_name=full_name,
                        private=private,
                        html_url=html_url,
                    )
                )

        link_header = response.headers.get("Link", "")
        has_next = 'rel="next"' in link_header
        truncated = has_next or len(raw) > limit

        req_id = response.headers.get("x-github-request-id")
        return (
            GitHubListRepositoriesOutput(
                repositories=repos,
                count=len(repos),
                truncated=truncated,
            ),
            attempt,
            req_id,
        )

    async def list_open_issues(
        self,
        *,
        owner: str,
        repository: str,
        limit: int = 50,
    ) -> tuple[GitHubListOpenIssuesOutput, int, str | None]:
        """List open issues (excluding pull requests) for a repository."""
        if (
            not GITHUB_IDENT_RE.match(owner)
            or not GITHUB_IDENT_RE.match(repository)
            or ".." in owner
            or ".." in repository
        ):
            raise GitHubClientError(
                "invalid_repository", "Invalid GitHub owner or repository identifier."
            )

        path = f"/repos/{owner}/{repository}/issues"
        issues: list[GitHubIssueItem] = []
        page = 1
        max_pages = 3
        total_attempts = 1
        truncated = False
        req_id: str | None = None

        while len(issues) < limit and page <= max_pages:
            response, attempt = await self._get_with_retry(
                path,
                params={"state": "open", "per_page": 100, "page": page},
            )
            total_attempts = max(total_attempts, attempt)
            req_id = response.headers.get("x-github-request-id") or req_id
            raw = response.json()
            if not isinstance(raw, list):
                raise GitHubClientError(
                    "github_invalid_response", "GitHub returned non-list issues payload."
                )

            for item in raw:
                if not isinstance(item, dict):
                    continue
                # GitHub REST /issues includes pull requests; exclude them explicitly
                if "pull_request" in item:
                    continue
                number = item.get("number")
                title = item.get("title")
                state = item.get("state")
                html_url = item.get("html_url")
                if (
                    isinstance(number, int)
                    and isinstance(title, str)
                    and isinstance(state, str)
                    and isinstance(html_url, str)
                ):
                    issues.append(
                        GitHubIssueItem(
                            number=number,
                            title=title,
                            state=state,
                            html_url=html_url,
                        )
                    )
                    if len(issues) >= limit:
                        break

            has_next = 'rel="next"' in response.headers.get("Link", "")
            if not has_next:
                break
            if len(issues) >= limit or page == max_pages:
                truncated = True
                break
            page += 1

        return (
            GitHubListOpenIssuesOutput(
                repository=f"{owner}/{repository}",
                count=len(issues),
                issues=issues,
                truncated=truncated,
            ),
            total_attempts,
            req_id,
        )
