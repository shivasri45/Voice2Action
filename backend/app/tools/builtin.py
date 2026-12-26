"""Built-in deterministic utility tools and authoritative registry builder."""

from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import Settings
from app.integrations.github.client import GitHubClient
from app.integrations.github.tools import register_github_tools
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.tools import register_sarvam_tools
from app.integrations.telegram.client import TelegramClient
from app.integrations.telegram.tools import register_telegram_tools
from app.tools.context import ToolExecutionContext
from app.tools.definitions import ToolDefinition
from app.tools.registry import HandlerExecutionOutcome, ToolRegistry
from app.tools.schemas import ToolRetryPolicy, ToolSideEffect

ClockFn = Callable[[], datetime]


class CurrentDatetimeInput(BaseModel):
    """Input schema for utility.current_datetime."""

    model_config = ConfigDict(extra="forbid")

    timezone: str = Field(default="UTC", min_length=1, max_length=64)


class CurrentDatetimeOutput(BaseModel):
    """Output schema for utility.current_datetime."""

    model_config = ConfigDict(extra="forbid")

    datetime: str
    timezone: str
    weekday: str
    iso: str
    date: str
    time: str


class ReportSection(BaseModel):
    """Single section in a structured text report."""

    model_config = ConfigDict(extra="forbid")

    heading: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=10000)


class CreateTextReportInput(BaseModel):
    """Input schema for utility.create_text_report."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    sections: list[ReportSection] = Field(default_factory=list, max_length=20)
    body: str | None = Field(default=None, min_length=1, max_length=20000)

    @model_validator(mode="after")
    def require_sections_or_body(self) -> "CreateTextReportInput":
        if not self.sections and not self.body:
            raise ValueError("Either 'sections' or 'body' must be provided.")
        return self


class CreateTextReportOutput(BaseModel):
    """Output schema for utility.create_text_report."""

    model_config = ConfigDict(extra="forbid")

    title: str
    format: str
    content: str
    report_text: str
    length: int


def register_utility_tools(
    registry: ToolRegistry,
    *,
    clock: ClockFn | None = None,
) -> None:
    """Register deterministic built-in utility tools."""
    now_fn: ClockFn = clock or (lambda: datetime.now(UTC))

    async def handle_current_datetime(
        params: BaseModel, _ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, CurrentDatetimeInput)
        try:
            tz = ZoneInfo(params.timezone)
        except ZoneInfoNotFoundError:
            return HandlerExecutionOutcome(
                status="failed",
                error_code="invalid_timezone",
                error_message=f"Invalid IANA timezone '{params.timezone}'.",
            )

        current = now_fn().astimezone(tz)
        iso_str = current.isoformat()
        output = CurrentDatetimeOutput(
            datetime=iso_str,
            timezone=params.timezone,
            weekday=current.strftime("%A"),
            iso=iso_str,
            date=current.date().isoformat(),
            time=current.time().strftime("%H:%M:%S"),
        )
        return HandlerExecutionOutcome(
            status="succeeded",
            output=output.model_dump(mode="json"),
        )

    async def handle_create_text_report(
        params: BaseModel, _ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, CreateTextReportInput)
        lines: list[str] = [f"# {params.title.strip()}"]
        if params.body:
            lines.append("")
            lines.append(params.body.strip())
        for section in params.sections:
            lines.append("")
            lines.append(f"## {section.heading.strip()}")
            lines.append("")
            lines.append(section.content.strip())

        rendered = "\n".join(lines)
        if len(rendered) > 50000:
            return HandlerExecutionOutcome(
                status="failed",
                error_code="report_too_large",
                error_message="Rendered report exceeds 50,000 character limit.",
            )

        output = CreateTextReportOutput(
            title=params.title.strip(),
            format="markdown",
            content=rendered,
            report_text=rendered,
            length=len(rendered),
        )
        return HandlerExecutionOutcome(
            status="succeeded",
            output=output.model_dump(mode="json"),
        )

    registry.register(
        ToolDefinition(
            id="utility.current_datetime",
            description="Return the current date and time in a validated IANA timezone.",
            integration="utility",
            input_model=CurrentDatetimeInput,
            output_model=CurrentDatetimeOutput,
            input_schema={
                "type": "object",
                "properties": {
                    "timezone": {"type": "string", "minLength": 1},
                },
                "required": [],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "datetime": {"type": "string"},
                    "timezone": {"type": "string"},
                    "weekday": {"type": "string"},
                    "iso": {"type": "string"},
                    "date": {"type": "string"},
                    "time": {"type": "string"},
                },
                "required": ["datetime", "timezone", "weekday", "iso", "date", "time"],
            },
            required_permissions=["utility.datetime.read"],
            side_effect=ToolSideEffect.READ_ONLY,
            required_config=[],
            default_timeout_seconds=5,
            timeout_seconds_max=30,
            retry_policy=ToolRetryPolicy(max_attempts=1),
        ),
        handle_current_datetime,
    )

    registry.register(
        ToolDefinition(
            id="utility.create_text_report",
            description="Format a structured markdown report from title and sections or body.",
            integration="utility",
            input_model=CreateTextReportInput,
            output_model=CreateTextReportOutput,
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "sections": {"type": "array"},
                    "body": {"type": "string", "minLength": 1},
                },
                "required": ["title"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "format": {"type": "string"},
                    "content": {"type": "string"},
                    "report_text": {"type": "string"},
                    "length": {"type": "integer"},
                },
                "required": ["title", "format", "content", "report_text", "length"],
            },
            required_permissions=["utility.report.generate"],
            side_effect=ToolSideEffect.INTERNAL_GENERATION,
            required_config=[],
            default_timeout_seconds=5,
            timeout_seconds_max=30,
            retry_policy=ToolRetryPolicy(max_attempts=1),
        ),
        handle_create_text_report,
    )


def build_tool_registry(
    *,
    settings: Settings,
    sarvam_http_client: SarvamHttpClient,
    github_client: GitHubClient,
    telegram_client: TelegramClient,
    clock: ClockFn | None = None,
) -> ToolRegistry:
    """Construct the authoritative ToolRegistry with all trusted tools."""
    registry = ToolRegistry()
    register_github_tools(registry, github_client)
    register_telegram_tools(registry, telegram_client, settings)
    register_sarvam_tools(registry, sarvam_http_client, settings)
    register_utility_tools(registry, clock=clock)
    return registry
