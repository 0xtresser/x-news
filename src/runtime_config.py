"""Runtime config — read effective values from `settings`, write changes
straight back to `.env`.

This is a single-user local app. There is no DB-backed overlay: `.env` is the
config file, the Settings page edits it, and the running process picks up the
new value via `setattr(settings, ...)` for hot-reload. On the next process
boot pydantic-settings reads the file and ends up at the same state.

Lists serialize as JSON (`SCAN_TOPICS=["ai","crypto"]`) to match the existing
file convention. Bools serialize as `true` / `false`. Empty string clears.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from src.config import ROOT_DIR, _normalize_proxy_url, log, settings
from src.dotenv_io import update_env_file


# Map of API field -> .env key. The settings attribute name matches the API key
# (lowercase) and the dotenv key is the uppercased form.
_RUNTIME_KEYS: dict[str, dict[str, Any]] = {
    "scan_interval_minutes": {"type": "int", "reschedule": True, "min": 5},
    "scan_topics": {"type": "list[str]", "reschedule": True},
    "scan_list_ids": {"type": "list[str]", "reschedule": True},
    "scan_include_timeline": {"type": "bool", "reschedule": True},
    "data_retention_days": {"type": "int", "min": 1},
    "bark_push_enabled": {"type": "bool"},
    "bark_key": {"type": "str"},
    "bark_server": {"type": "str"},
    "bark_push_threshold_passive": {"type": "float"},
    "bark_push_threshold_active": {"type": "float"},
    "lark_webhook_url": {"type": "str"},
    "lark_webhook_secret": {"type": "str"},
    "llm_provider": {"type": "str"},
    "llm_model": {"type": "str"},
    "llm_base_url": {"type": "str"},
    "llm_api_key": {"type": "str"},
    "delay_follow": {"type": "float", "min": 0},
    "delay_list": {"type": "float", "min": 0},
    "delay_browse": {"type": "float", "min": 0},
    "delay_default": {"type": "float", "min": 0},
    "proxy_url": {"type": "proxy", "restart_required": True},
    "twitter_proxy_url": {"type": "proxy", "restart_required": True},
}


def _proxy_dump_out(value: Any) -> str:
    """Mask user:pass in proxy URLs but keep host/port visible."""
    if not value:
        return ""
    try:
        p = urlparse(str(value))
        if p.username or p.password:
            netloc = f"***@{p.hostname or ''}"
            if p.port:
                netloc += f":{p.port}"
            return f"{p.scheme}://{netloc}"
        return str(value)
    except Exception:
        return "***"


class RuntimeSettings(BaseModel):
    scan_interval_minutes: int = 30
    scan_topics: list[str] = Field(default_factory=list)
    scan_list_ids: list[str] = Field(default_factory=list)
    scan_include_timeline: bool = True
    data_retention_days: int = 14
    bark_push_enabled: bool = False
    bark_key: str = ""
    bark_server: str = "https://api.day.app"
    bark_push_threshold_passive: float = 6.0
    bark_push_threshold_active: float = 8.0
    lark_webhook_url: str = ""
    lark_webhook_secret: str = ""
    llm_provider: str = "minimax"
    llm_model: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    delay_follow: float = 60.0
    delay_list: float = 30.0
    delay_browse: float = 3.0
    delay_default: float = 3.0
    proxy_url: str = ""
    twitter_proxy_url: str = ""
    # Meta — currently unused on read, set by `apply_runtime_updates` when a
    # restart-required field changed.
    restart_required: bool = False


class RuntimeUpdatePayload(BaseModel):
    """Partial update — only fields explicitly set are applied."""

    model_config = {"extra": "ignore"}

    scan_interval_minutes: int | None = None
    scan_topics: list[str] | None = None
    scan_list_ids: list[str] | None = None
    scan_include_timeline: bool | None = None
    data_retention_days: int | None = None
    bark_push_enabled: bool | None = None
    bark_key: str | None = None
    bark_server: str | None = None
    bark_push_threshold_passive: float | None = None
    bark_push_threshold_active: float | None = None
    lark_webhook_url: str | None = None
    lark_webhook_secret: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    delay_follow: float | None = None
    delay_list: float | None = None
    delay_browse: float | None = None
    delay_default: float | None = None
    proxy_url: str | None = None
    twitter_proxy_url: str | None = None


def _parse_value(key: str, value: Any) -> Any:
    spec = _RUNTIME_KEYS[key]
    t = spec["type"]
    if t == "str":
        return str(value or "")
    if t == "int":
        v = int(value)
        if "min" in spec and v < spec["min"]:
            raise ValueError(f"{key} must be >= {spec['min']}")
        return v
    if t == "float":
        v = float(value)
        if "min" in spec and v < spec["min"]:
            raise ValueError(f"{key} must be >= {spec['min']}")
        return v
    if t == "bool":
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if t == "list[str]":
        if value is None:
            return []
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, list):
            raise ValueError(f"{key} must be a list")
        return [str(x).strip() for x in value if str(x).strip()]
    if t == "proxy":
        return _normalize_proxy_url(str(value or ""))
    raise ValueError(f"Unknown type for {key}: {t}")


def get_runtime_view() -> RuntimeSettings:
    """Snapshot of the in-process effective settings. Values render as-is —
    this is a single-user local app, so the user is allowed to see the
    cleartext API keys and proxy credentials they themselves entered.
    """
    data: dict[str, Any] = {}
    for key in _RUNTIME_KEYS:
        live_value = getattr(settings, key, None)
        if _RUNTIME_KEYS[key]["type"] == "list[str]":
            data[key] = list(live_value or [])
        elif _RUNTIME_KEYS[key]["type"] == "proxy":
            # Show the configured value verbatim; UI input controls visibility.
            data[key] = str(live_value or "")
        elif live_value is None:
            data[key] = ""
        else:
            data[key] = live_value
    if not data.get("bark_push_threshold_active"):
        data["bark_push_threshold_active"] = settings.resolved_bark_push_threshold_active
    return RuntimeSettings(**data)


def apply_runtime_updates(
    payload: RuntimeUpdatePayload,
) -> tuple[RuntimeSettings, set[str]]:
    """Validate, write the touched fields back to `.env`, mutate `settings`.

    Returns (current_view, changed_keys). Raises ValueError on bad input.
    """
    payload_dict = payload.model_dump(exclude_unset=True)
    parsed_changes: dict[str, Any] = {}
    needs_reschedule = False

    for key, raw in payload_dict.items():
        if key not in _RUNTIME_KEYS:
            continue
        try:
            parsed = _parse_value(key, raw)
        except Exception as exc:
            raise ValueError(f"{key}: {exc}") from exc
        parsed_changes[key] = parsed
        if _RUNTIME_KEYS[key].get("reschedule"):
            needs_reschedule = True

    if not parsed_changes:
        return get_runtime_view(), set()

    # Persist to .env first — if the disk write fails, do NOT mutate the
    # in-process settings, so the running process and the file stay aligned.
    env_updates = {key.upper(): parsed_changes[key] for key in parsed_changes}
    update_env_file(_dotenv_path(), env_updates)

    for key, value in parsed_changes.items():
        setattr(settings, key, value)

    if needs_reschedule:
        try:
            from src.scheduler import reschedule_scan_cycle

            reschedule_scan_cycle()
        except Exception as exc:
            log.warning(f"[runtime] Scheduler reschedule failed (non-fatal): {exc}")

    view = get_runtime_view()
    if any(_RUNTIME_KEYS[k].get("restart_required") for k in parsed_changes):
        view = view.model_copy(update={"restart_required": True})
    return view, set(parsed_changes.keys())


def _dotenv_path():
    return ROOT_DIR / ".env"
