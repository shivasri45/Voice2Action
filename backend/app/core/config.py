"""Environment-based application configuration."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Voice2Action API")
    app_env: Literal["development", "test", "staging", "production"] = Field(
        default="development"
    )
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    api_v1_prefix: str = Field(default="/api/v1")

    database_url: str = Field(default="sqlite:///./voice2action.db")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Sarvam AI settings (optional at startup; required when AI endpoints are called)
    sarvam_api_key: SecretStr | None = Field(default=None)
    sarvam_base_url: str = Field(default="https://api.sarvam.ai")
    sarvam_stt_model: str = Field(default="saaras:v4", min_length=1, max_length=64)
    sarvam_llm_model: str = Field(default="sarvam-105b", min_length=1, max_length=64)
    sarvam_tts_model: str = Field(default="bulbul:v3", min_length=1, max_length=64)
    sarvam_tts_speaker: str = Field(default="shubh", min_length=1, max_length=64)
    sarvam_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    sarvam_max_retries: int = Field(default=2, ge=0, le=5)

    # Compiler limits (Phase 3)
    compiler_max_nodes: int = Field(default=25, ge=1, le=100)
    compiler_max_depth: int = Field(default=12, ge=1, le=50)
    compiler_max_instruction_length: int = Field(default=2000, ge=100, le=4000)
    compiler_max_clarifications: int = Field(default=5, ge=1, le=10)
    compiler_max_tokens: int = Field(default=2048, ge=256, le=4096)

    # External Integrations & Tool Registry (Phase 4)
    github_token: SecretStr | None = Field(default=None)
    github_default_owner: str | None = Field(default=None, max_length=100)
    github_default_repository: str | None = Field(default=None, max_length=100)

    telegram_bot_token: SecretStr | None = Field(default=None)
    telegram_allowed_chat_id: str | None = Field(default=None, max_length=64)

    integration_timeout_seconds: float = Field(default=20.0, ge=1.0, le=60.0)
    integration_max_retries: int = Field(default=2, ge=0, le=4)
    max_tool_output_bytes: int = Field(default=262144, ge=4096, le=1048576)
    enable_local_tool_testing: bool = Field(default=False)

    # Workflow Execution Engine bounds (Phase 5)
    engine_max_concurrent_runs: int = Field(default=4, ge=1, le=20)
    engine_max_workflow_duration_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    engine_max_node_duration_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    engine_max_node_attempts: int = Field(default=3, ge=1, le=5)
    engine_max_retained_output_bytes: int = Field(default=524288, ge=8192, le=2097152)

    # Automated Scheduling & Recovery (Phase 6)
    scheduler_enabled: bool = Field(default=True)
    scheduler_min_interval_seconds: int = Field(default=300, ge=60, le=86400)
    scheduler_max_active_schedules: int = Field(default=50, ge=1, le=500)
    scheduler_max_preview_count: int = Field(default=10, ge=1, le=20)
    scheduler_misfire_grace_seconds: int = Field(default=60, ge=10, le=3600)
    scheduler_shutdown_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0)

    # Security & Resource Protection (Phase 9)
    demo_access_token: SecretStr | None = Field(default=None)
    ai_rate_limit_per_minute: int = Field(default=30, ge=0, le=600)

    @field_validator("github_token", "telegram_bot_token", "demo_access_token", mode="before")
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        """Treat blank secret env values as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "github_default_owner",
        "github_default_repository",
        "telegram_allowed_chat_id",
        mode="before",
    )
    @classmethod
    def empty_optional_str_to_none(cls, value: object) -> object:
        """Treat blank optional strings as None."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("sarvam_api_key", mode="before")
    @classmethod
    def empty_api_key_to_none(cls, value: object) -> object:
        """Treat blank SARVAM_API_KEY env values as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("sarvam_base_url")
    @classmethod
    def normalize_sarvam_base_url(cls, value: str) -> str:
        """Ensure Sarvam base URL uses HTTPS/HTTP and has no trailing slash."""
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("https://", "http://")):
            raise ValueError("SARVAM_BASE_URL must start with https:// or http://")
        return stripped

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Support comma-separated strings or JSON arrays for CORS_ORIGINS."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("Invalid CORS_ORIGINS format")

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Normalize log level to uppercase."""
        return value.upper()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
