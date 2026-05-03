"""Centralised configuration loaded from .env."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


def _normalize_proxy_url(value: Any) -> Any:
    """Accept provider-style host:port:user:pass and convert to a proxy URL."""
    if not isinstance(value, str):
        return value

    raw = value.strip()
    if not raw or "://" in raw:
        return raw

    parts = raw.split(":", 3)
    if len(parts) != 4:
        return raw

    host, port, username, password = [part.strip() for part in parts]
    if not all((host, port, username, password)) or not port.isdigit():
        return raw

    return f"http://{quote(username, safe='')}:{quote(password, safe='')}@{host}:{port}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Twitter credentials
    twitter_username: str = ""
    twitter_email: str = ""
    twitter_password: str = ""

    # LLM (OpenAI-compatible provider)
    llm_provider: str = "minimax"
    llm_api_key: str = ""
    llm_model: str = "MiniMax-M2.5"
    llm_base_url: str = "https://api.minimax.io/v1"

    # Generic network proxy. Used as a fallback for Twitter when TWITTER_PROXY_URL is empty.
    # This is useful for local Clash/V2Ray ports such as http://127.0.0.1:7897.
    proxy_url: str = ""

    # Twitter proxy. If set, it takes precedence over PROXY_URL.
    # All Twitter API traffic (twikit + cookie verification) routes through the resolved URL.
    # Format: http://<user>:<pass>@<host>:<port>
    # Legacy provider format host:port:user:pass is accepted and normalized.
    twitter_proxy_url: str = ""

    @field_validator("proxy_url", "twitter_proxy_url", mode="before")
    @classmethod
    def _normalize_configured_proxy_url(cls, value: Any) -> Any:
        return _normalize_proxy_url(value)

    @property
    def resolved_twitter_proxy_url(self) -> str:
        """Proxy used for Twitter calls: TWITTER_PROXY_URL first, then PROXY_URL."""
        return self.twitter_proxy_url or self.proxy_url

    # Bark iOS push notifications (optional). Pushes high-importance tweets /
    # events to the user's phone. Disabled by default; enable by setting
    # BARK_PUSH_ENABLED=true plus a non-empty BARK_KEY.
    bark_push_enabled: bool = False
    bark_key: str = ""
    bark_server: str = "https://api.day.app"
    # Score thresholds on the 1-10 event hotness scale.
    # How a score X is handled (with the defaults 6.0 / 8.0):
    #   X >= bark_push_threshold_active (8.0)             -> level 1: active popup, sound=silence
    #   bark_push_threshold_passive (6.0) <= X < ACTIVE   -> level 2: passive, sound=silence
    #   X < bark_push_threshold_passive (6.0)             -> NOT pushed at all
    # Set PASSIVE = ACTIVE to disable the passive tier (only active popups push).
    bark_push_threshold_passive: float = 6.0
    bark_push_threshold_active: float | None = None
    # Deprecated compatibility fallback for older .env files.
    bark_push_threshold_critical: float | None = None

    @property
    def resolved_bark_push_threshold_active(self) -> float:
        if self.bark_push_threshold_active is not None:
            return self.bark_push_threshold_active
        if self.bark_push_threshold_critical is not None:
            return self.bark_push_threshold_critical
        return 8.0

    # Paths
    data_dir: str = "data"
    cookie_path: str = "data/cookies.json"

    # Per-operation delay defaults (seconds between consecutive API calls)
    delay_follow: float = Field(
        default=60.0, description="Delay for follow / unfollow operations"
    )
    delay_list: float = Field(
        default=30.0,
        description="Delay for add-to-list operations (30s+ recommended to avoid spam guard)",
    )
    delay_browse: float = Field(
        default=3.0, description="Delay for tweet fetching / pagination"
    )
    delay_default: float = Field(
        default=3.0, description="Delay for all other batch operations"
    )

    # Logging
    log_level: str = "INFO"

    # Web server
    web_port: int = 8000
    enable_scheduler: bool = True

    # Scanner
    scan_interval_minutes: int = 30
    scan_topics: list[str] = Field(
        default_factory=lambda: ["ai", "crypto", "finance", "invest"]
    )
    scan_list_ids: list[str] = Field(default_factory=list)
    scan_include_timeline: bool = True
    data_retention_days: int = 14

    # Lark (飞书)
    lark_webhook_url: str = ""
    lark_webhook_secret: str = ""

    @property
    def data_full_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else ROOT_DIR / p

    @property
    def cookie_full_path(self) -> Path:
        p = Path(self.cookie_path)
        return p if p.is_absolute() else ROOT_DIR / p


settings = Settings()


def setup_logging() -> None:
    from rich.logging import RichHandler

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[RichHandler(rich_tracebacks=True, markup=True)],
    )


log = logging.getLogger("x-news")
