"""Unit tests for the central ToolRegistry, permissions, and confirmation tokens."""

import asyncio
from typing import Any

import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.tools.context import ToolExecutionContext
from app.tools.definitions import ToolDefinition
from app.tools.exceptions import (
    ToolConfigurationError,
    ToolNotFoundError,
    ToolPermissionDeniedError,
    ToolRegistrationError,
    ToolValidationError,
)
from app.tools.registry import HandlerExecutionOutcome, ToolRegistry
from app.tools.schemas import ToolSideEffect


class _EchoIn(BaseModel):
    text: str


class _EchoOut(BaseModel):
    echoed: str


def _make_def(
    tool_id: str = "utility.echo",
    *,
    side_effect: ToolSideEffect = ToolSideEffect.READ_ONLY,
    required_config: list[str] | None = None,
    requires_confirmation: bool = False,
    timeout: int = 5,
) -> ToolDefinition:
    return ToolDefinition(
        id=tool_id,
        description="Echo",
        integration="utility",
        input_model=_EchoIn,
        output_model=_EchoOut,
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"echoed": {"type": "string"}}},
        required_permissions=["utility.echo.run"],
        side_effect=side_effect,
        required_config=required_config or [],
        default_timeout_seconds=timeout,
        requires_confirmation=requires_confirmation,
    )


def test_registry_rejects_duplicate_and_invalid_ids() -> None:
    registry = ToolRegistry()
    registry.register(_make_def("utility.echo"))
    with pytest.raises(ToolRegistrationError, match="Duplicate"):
        registry.register(_make_def("utility.echo"))
    with pytest.raises(ToolRegistrationError, match="Invalid"):
        registry.register(_make_def("BadToolName"))


@pytest.mark.anyio
async def test_registry_unknown_tool_and_invalid_input() -> None:
    registry = ToolRegistry()

    async def ok_handler(
        params: BaseModel, _ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, _EchoIn)
        return HandlerExecutionOutcome(status="succeeded", output={"echoed": params.text})

    registry.register(_make_def("utility.echo"), ok_handler)
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"utility.echo.run"},
    )
    settings = Settings(app_env="test")

    with pytest.raises(ToolNotFoundError):
        await registry.invoke(
            tool_id="utility.missing", params={}, context=ctx, settings=settings
        )

    with pytest.raises(ToolValidationError):
        await registry.invoke(
            tool_id="utility.echo", params={"wrong": 1}, context=ctx, settings=settings
        )


@pytest.mark.anyio
async def test_registry_rejects_missing_permissions_and_unconfigured() -> None:
    registry = ToolRegistry()

    async def ok_handler(_p: BaseModel, _c: ToolExecutionContext) -> HandlerExecutionOutcome:
        return HandlerExecutionOutcome(status="succeeded", output={"echoed": "ok"})

    registry.register(
        _make_def("github.sample", required_config=["GITHUB_TOKEN"]),
        ok_handler,
    )
    settings = Settings(app_env="test", github_token=None)

    no_perm_ctx = ToolExecutionContext(request_id="req-1", authorized_capabilities=set())
    with pytest.raises(ToolPermissionDeniedError):
        await registry.invoke(
            tool_id="github.sample",
            params={"text": "hi"},
            context=no_perm_ctx,
            settings=settings,
        )

    perm_ctx = ToolExecutionContext(
        request_id="req-1", authorized_capabilities={"utility.echo.run"}
    )
    with pytest.raises(ToolConfigurationError):
        await registry.invoke(
            tool_id="github.sample",
            params={"text": "hi"},
            context=perm_ctx,
            settings=settings,
        )


@pytest.mark.anyio
async def test_registry_invalid_output_and_timeout_indeterminate() -> None:
    registry = ToolRegistry()

    async def bad_out(_p: BaseModel, _c: ToolExecutionContext) -> HandlerExecutionOutcome:
        return HandlerExecutionOutcome(status="succeeded", output={"wrong_key": 123})

    async def slow_write(_p: BaseModel, _c: ToolExecutionContext) -> HandlerExecutionOutcome:
        await asyncio.sleep(2.0)
        return HandlerExecutionOutcome(status="succeeded", output={"echoed": "done"})

    registry.register(_make_def("utility.bad_out"), bad_out)
    registry.register(
        _make_def(
            "telegram.slow",
            side_effect=ToolSideEffect.EXTERNAL_WRITE,
            timeout=1,
            requires_confirmation=True,
        ),
        slow_write,
    )
    settings = Settings(app_env="test")
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"utility.echo.run"},
    )

    bad_res = await registry.invoke(
        tool_id="utility.bad_out", params={"text": "hi"}, context=ctx, settings=settings
    )
    assert bad_res.status == "failed"
    assert bad_res.error is not None and bad_res.error.code == "invalid_tool_output"

    token, _ = registry.confirmations.issue(
        tool_id="telegram.slow", destination="", params={"text": "hi"}
    )
    ctx_confirm = ToolExecutionContext(
        request_id="req-2",
        authorized_capabilities={"utility.echo.run"},
        confirmation_token=token,
    )
    timeout_res = await registry.invoke(
        tool_id="telegram.slow",
        params={"text": "hi"},
        context=ctx_confirm,
        settings=settings,
    )
    assert timeout_res.status == "indeterminate"
    assert timeout_res.error is not None and timeout_res.error.code == "tool_timeout"


@pytest.mark.anyio
async def test_registry_requires_confirmation_for_external_write() -> None:
    registry = ToolRegistry()

    async def ok_handler(p: Any, _c: ToolExecutionContext) -> HandlerExecutionOutcome:
        return HandlerExecutionOutcome(status="succeeded", output={"echoed": p.text})

    registry.register(
        _make_def(
            "telegram.confirm_test",
            side_effect=ToolSideEffect.EXTERNAL_WRITE,
            requires_confirmation=True,
        ),
        ok_handler,
    )
    settings = Settings(app_env="test")
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"utility.echo.run"},
    )
    with pytest.raises(ToolPermissionDeniedError):
        await registry.invoke(
            tool_id="telegram.confirm_test",
            params={"text": "hi"},
            context=ctx,
            settings=settings,
        )
