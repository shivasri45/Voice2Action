"""Integration status tracking and non-destructive connection verification."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.integrations.github.client import GitHubClient, GitHubClientError
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamError
from app.integrations.sarvam.schemas import ChatMessage
from app.integrations.sarvam.text_generation import SarvamLLMClient
from app.integrations.telegram.client import TelegramClient, TelegramClientError
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolStatus


class IntegrationStatusItem(BaseModel):
    """Sanitized status of an integration (never exposes credentials)."""

    model_config = ConfigDict(extra="forbid")

    id: Literal["github", "telegram", "sarvam", "utility"]
    display_name: str
    description: str
    status: ToolStatus
    configured: bool
    verified: bool | None = None
    last_verified_at: datetime | None = None
    last_error: str | None = None
    tools: list[str]
    setup_hint: str


class IntegrationListResponse(BaseModel):
    """Response payload for GET /api/v1/integrations."""

    model_config = ConfigDict(extra="forbid")

    integrations: list[IntegrationStatusItem]


@dataclass
class _VerificationRecord:
    verified: bool
    verified_at: datetime
    error: str | None = None


class IntegrationService:
    """Manages integration status and provider connectivity checks."""

    def __init__(
        self,
        *,
        settings: Settings,
        github_client: GitHubClient,
        telegram_client: TelegramClient,
        sarvam_http_client: SarvamHttpClient,
    ) -> None:
        self._settings = settings
        self._github = github_client
        self._telegram = telegram_client
        self._sarvam_http = sarvam_http_client
        self._records: dict[str, _VerificationRecord] = {}

    def verified_map(self) -> dict[str, bool]:
        """Return integration -> verified boolean for integrations tested so far."""
        return {k: v.verified for k, v in self._records.items()}

    def _is_configured(self, integration_id: str) -> bool:
        if integration_id == "github":
            return self._settings.github_token is not None
        if integration_id == "telegram":
            return self._settings.telegram_bot_token is not None and bool(
                self._settings.telegram_allowed_chat_id
            )
        if integration_id == "sarvam":
            return self._settings.sarvam_api_key is not None
        return True

    def _status_for(self, integration_id: str) -> ToolStatus:
        if integration_id == "utility":
            return ToolStatus.AVAILABLE
        if not self._is_configured(integration_id):
            return ToolStatus.IMPLEMENTED_UNCONFIGURED
        rec = self._records.get(integration_id)
        if rec is None:
            return ToolStatus.CONFIGURED_UNVERIFIED
        return ToolStatus.AVAILABLE if rec.verified else ToolStatus.UNAVAILABLE

    def list_integrations(self, registry: ToolRegistry) -> list[IntegrationStatusItem]:
        """List all integrations and their current status without network calls."""
        tools_by_integration: dict[str, list[str]] = {
            "github": [],
            "telegram": [],
            "sarvam": [],
            "utility": [],
        }
        for definition in registry.list_definitions():
            tools_by_integration.setdefault(definition.integration, []).append(definition.id)

        specs: list[
            tuple[Literal["github", "telegram", "sarvam", "utility"], str, str, str]
        ] = [
            (
                "github",
                "GitHub",
                "Read-only access to repositories and open issues.",
                "Set GITHUB_TOKEN in backend/.env",
            ),
            (
                "telegram",
                "Telegram Bot",
                "Send explicitly confirmed notifications to an approved chat.",
                "Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_CHAT_ID in backend/.env",
            ),
            (
                "sarvam",
                "Sarvam AI",
                "Multilingual speech-to-text, LLM compilation/summarization, and TTS.",
                "Set SARVAM_API_KEY in backend/.env",
            ),
            (
                "utility",
                "Built-in Utilities",
                "Deterministic datetime and markdown text report tools.",
                "No configuration required.",
            ),
        ]

        items: list[IntegrationStatusItem] = []
        for int_id, display, desc, hint in specs:
            rec = self._records.get(int_id)
            items.append(
                IntegrationStatusItem(
                    id=int_id,
                    display_name=display,
                    description=desc,
                    status=self._status_for(int_id),
                    configured=self._is_configured(int_id),
                    verified=True if int_id == "utility" else (rec.verified if rec else None),
                    last_verified_at=rec.verified_at if rec else None,
                    last_error=rec.error if rec else None,
                    tools=tools_by_integration.get(int_id, []),
                    setup_hint=hint,
                )
            )
        return items

    async def test_integration(
        self, integration_id: str, registry: ToolRegistry
    ) -> IntegrationStatusItem:
        """Verify connectivity for a single integration without sending Telegram messages."""
        now = datetime.now(UTC)
        if integration_id == "github":
            try:
                await self._github.verify_connection()
                self._records["github"] = _VerificationRecord(verified=True, verified_at=now)
            except GitHubClientError as exc:
                self._records["github"] = _VerificationRecord(
                    verified=False, verified_at=now, error=exc.message
                )
        elif integration_id == "telegram":
            try:
                await self._telegram.verify_connection()
                self._records["telegram"] = _VerificationRecord(verified=True, verified_at=now)
            except TelegramClientError as exc:
                self._records["telegram"] = _VerificationRecord(
                    verified=False, verified_at=now, error=exc.message
                )
        elif integration_id == "sarvam":
            llm = SarvamLLMClient(http_client=self._sarvam_http, settings=self._settings)
            try:
                await llm.generate_text(
                    [ChatMessage(role="user", content="Reply with OK")],
                    temperature=0.0,
                    max_tokens=5,
                )
                self._records["sarvam"] = _VerificationRecord(verified=True, verified_at=now)
            except SarvamError as exc:
                self._records["sarvam"] = _VerificationRecord(
                    verified=False, verified_at=now, error=exc.message
                )
        elif integration_id == "utility":
            self._records["utility"] = _VerificationRecord(verified=True, verified_at=now)

        for item in self.list_integrations(registry):
            if item.id == integration_id:
                return item
        raise ValueError(f"Unknown integration '{integration_id}'.")
