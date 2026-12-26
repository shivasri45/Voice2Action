"""GitHub tool definitions and handlers for the central ToolRegistry."""

from pydantic import BaseModel

from app.integrations.github.client import GitHubClient, GitHubClientError
from app.integrations.github.schemas import (
    GitHubListOpenIssuesInput,
    GitHubListOpenIssuesOutput,
    GitHubListRepositoriesInput,
    GitHubListRepositoriesOutput,
)
from app.tools.context import ToolExecutionContext
from app.tools.definitions import ToolDefinition
from app.tools.registry import HandlerExecutionOutcome, ToolRegistry
from app.tools.schemas import ToolRetryPolicy, ToolSideEffect


def register_github_tools(registry: ToolRegistry, github_client: GitHubClient) -> None:
    """Register read-only GitHub tools with the central ToolRegistry."""

    async def handle_list_repositories(
        params: BaseModel, _ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, GitHubListRepositoriesInput)
        try:
            output, attempt, req_id = await github_client.list_repositories(
                owner=params.owner,
                limit=params.limit,
            )
            return HandlerExecutionOutcome(
                status="succeeded",
                output=output.model_dump(mode="json"),
                attempt=attempt,
                provider_request_id=req_id,
            )
        except GitHubClientError as exc:
            return HandlerExecutionOutcome(
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
            )

    async def handle_list_open_issues(
        params: BaseModel, _ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, GitHubListOpenIssuesInput)
        try:
            output, attempt, req_id = await github_client.list_open_issues(
                owner=params.owner,
                repository=params.repository,
                limit=params.limit,
            )
            return HandlerExecutionOutcome(
                status="succeeded",
                output=output.model_dump(mode="json"),
                attempt=attempt,
                provider_request_id=req_id,
            )
        except GitHubClientError as exc:
            return HandlerExecutionOutcome(
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
            )

    registry.register(
        ToolDefinition(
            id="github.list_repositories",
            description="List GitHub repositories accessible to the configured account.",
            integration="github",
            input_model=GitHubListRepositoriesInput,
            output_model=GitHubListRepositoriesOutput,
            input_schema={
                "type": "object",
                "properties": {
                    "owner": {"type": "string", "minLength": 1},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                "required": [],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "repositories": {"type": "array"},
                    "count": {"type": "integer"},
                    "truncated": {"type": "boolean"},
                },
                "required": ["repositories", "count", "truncated"],
            },
            required_permissions=["github.repositories.read"],
            side_effect=ToolSideEffect.READ_ONLY,
            required_config=["GITHUB_TOKEN"],
            default_timeout_seconds=20,
            timeout_seconds_max=30,
            retry_policy=ToolRetryPolicy(
                max_attempts=3, retry_on_timeout=True, retry_on_5xx=True
            ),
        ),
        handle_list_repositories,
    )

    registry.register(
        ToolDefinition(
            id="github.list_open_issues",
            description="Retrieve open issues (excluding PRs) from a GitHub repository.",
            integration="github",
            input_model=GitHubListOpenIssuesInput,
            output_model=GitHubListOpenIssuesOutput,
            input_schema={
                "type": "object",
                "properties": {
                    "owner": {"type": "string", "minLength": 1},
                    "repository": {"type": "string", "minLength": 1},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                "required": ["owner", "repository"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "repository": {"type": "string"},
                    "count": {"type": "integer"},
                    "issues": {"type": "array"},
                    "truncated": {"type": "boolean"},
                },
                "required": ["repository", "count", "issues", "truncated"],
            },
            required_permissions=["github.issues.read"],
            side_effect=ToolSideEffect.READ_ONLY,
            required_config=["GITHUB_TOKEN"],
            default_timeout_seconds=20,
            timeout_seconds_max=30,
            retry_policy=ToolRetryPolicy(
                max_attempts=3, retry_on_timeout=True, retry_on_5xx=True
            ),
        ),
        handle_list_open_issues,
    )
