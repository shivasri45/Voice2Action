"""Reusable async Telegram Bot API client with safe uncertainty handling."""

from datetime import UTC, datetime

import httpx

from app.core.config import Settings
from app.integrations.telegram.schemas import TelegramSendMessageOutput


class TelegramClientError(Exception):
    """Sanitized Telegram provider error."""

    def __init__(self, code: str, message: str, *, uncertain: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.uncertain = uncertain


class TelegramClient:
    """Async Telegram Bot API client (never auto-retries sendMessage on timeout)."""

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
            base_url="https://api.telegram.org",
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        """Close underlying HTTPX connection pool."""
        await self._client.aclose()

    def _bot_prefix(self) -> str:
        if self._settings.telegram_bot_token is None:
            raise TelegramClientError(
                "telegram_not_configured", "TELEGRAM_BOT_TOKEN is not configured."
            )
        return f"/bot{self._settings.telegram_bot_token.get_secret_value()}"

    async def verify_connection(self) -> str:
        """Verify bot token (getMe) and approved chat (getChat) without sending messages."""
        prefix = self._bot_prefix()
        try:
            me_res = await self._client.get(f"{prefix}/getMe")
        except httpx.TimeoutException as exc:
            raise TelegramClientError(
                "telegram_timeout", "Telegram verification timed out."
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramClientError(
                "telegram_network_error", "Unable to reach Telegram Bot API."
            ) from exc

        if me_res.status_code in (401, 404):
            raise TelegramClientError(
                "telegram_auth_failed", "Telegram bot token was rejected."
            )
        if me_res.status_code >= 400:
            raise TelegramClientError(
                "telegram_provider_error",
                f"Telegram API returned status {me_res.status_code}.",
            )

        me_data = me_res.json()
        if not isinstance(me_data, dict) or not me_data.get("ok"):
            raise TelegramClientError(
                "telegram_invalid_response", "Telegram getMe returned ok=false."
            )
        bot_username = (me_data.get("result") or {}).get("username", "bot")

        if not self._settings.telegram_allowed_chat_id:
            raise TelegramClientError(
                "telegram_not_configured",
                "TELEGRAM_ALLOWED_CHAT_ID is not configured.",
            )

        try:
            chat_res = await self._client.get(
                f"{prefix}/getChat",
                params={"chat_id": self._settings.telegram_allowed_chat_id},
            )
        except httpx.HTTPError as exc:
            raise TelegramClientError(
                "telegram_chat_unreachable",
                "Could not verify approved Telegram chat destination.",
            ) from exc

        if chat_res.status_code >= 400 or not chat_res.json().get("ok"):
            raise TelegramClientError(
                "telegram_chat_unavailable",
                "Approved Telegram chat is unavailable or bot lacks access.",
            )

        return str(bot_username)

    async def send_message(self, *, chat_id: str, text: str) -> TelegramSendMessageOutput:
        """Send a plain-text message without unsafe auto-retries on timeout."""
        prefix = self._bot_prefix()
        try:
            response = await self._client.post(
                f"{prefix}/sendMessage",
                json={"chat_id": chat_id, "text": text},
            )
        except httpx.TimeoutException as exc:
            # Ambiguous delivery: provider may have already delivered the message
            raise TelegramClientError(
                "telegram_delivery_uncertain",
                "Telegram sendMessage timed out; delivery status is uncertain.",
                uncertain=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramClientError(
                "telegram_delivery_uncertain",
                "Telegram sendMessage encountered a network error; delivery is uncertain.",
                uncertain=True,
            ) from exc

        if response.status_code == 401:
            raise TelegramClientError(
                "telegram_auth_failed", "Telegram bot token was rejected."
            )
        if response.status_code == 403:
            raise TelegramClientError(
                "telegram_bot_blocked",
                "Bot was blocked by recipient or lacks permission to message chat.",
            )
        if response.status_code == 429:
            raise TelegramClientError(
                "telegram_rate_limited", "Telegram API rate limit exceeded."
            )
        if response.status_code >= 400:
            raise TelegramClientError(
                "telegram_provider_error",
                f"Telegram API rejected message (status {response.status_code}).",
            )

        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("ok"):
            raise TelegramClientError(
                "telegram_invalid_response", "Telegram sendMessage returned ok=false."
            )

        result = payload.get("result") or {}
        message_id = result.get("message_id")
        unix_date = result.get("date")
        if not isinstance(message_id, int):
            raise TelegramClientError(
                "telegram_invalid_response",
                "Telegram response is missing integer message_id.",
            )

        sent_at = (
            datetime.fromtimestamp(unix_date, tz=UTC).isoformat()
            if isinstance(unix_date, int)
            else datetime.now(UTC).isoformat()
        )
        return TelegramSendMessageOutput(
            status="sent",
            message_id=message_id,
            sent_at=sent_at,
            sent=True,
        )
