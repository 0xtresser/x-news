"""Health endpoints — proxy probe, LLM status, service probes table view."""

from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.api.schemas import (
    HealthProbesResponse,
    LlmStatus,
    ProxyStatus,
    ServiceProbeInfo,
)
from src.config import settings
from src.db import crud
from src.db.engine import get_db
from src.runtime_config import _proxy_dump_out


def _preview_key(value: str) -> str:
    """Show first/last 4 chars of a secret so the user can confirm at a glance
    that the configured value matches what they expect, without dumping the
    cleartext into a card title."""
    if not value:
        return ""
    if len(value) <= 8:
        return value[:2] + "***"
    return f"{value[:4]}…{value[-4:]}"

router = APIRouter(prefix="/health", tags=["health"])


def _db():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("/proxy", response_model=ProxyStatus)
async def proxy_status() -> ProxyStatus:
    """Verify the Twitter proxy reachability and report egress IP."""
    proxy = settings.resolved_twitter_proxy_url
    if not proxy:
        return ProxyStatus(configured=False, masked_url="", error="no proxy configured")

    started = time.perf_counter()
    try:
        # Use ifconfig.me through the configured proxy.
        async with httpx.AsyncClient(proxy=proxy, timeout=8.0) as client:
            resp = await client.get("https://ifconfig.me/ip")
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code >= 400:
            return ProxyStatus(
                configured=True,
                masked_url=_proxy_dump_out(proxy),
                latency_ms=latency,
                error=f"HTTP {resp.status_code}",
            )
        return ProxyStatus(
            configured=True,
            masked_url=_proxy_dump_out(proxy),
            egress_ip=resp.text.strip(),
            latency_ms=latency,
        )
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return ProxyStatus(
            configured=True,
            masked_url=_proxy_dump_out(proxy),
            latency_ms=latency,
            error=str(exc)[:200],
        )


@router.get("/llm", response_model=LlmStatus)
def llm_status(db: Session = Depends(_db)) -> LlmStatus:
    """Live LLM config + last-call summary read from app_settings."""
    last_status = crud.get_app_setting(db, "runtime.llm_last_call_status")
    last_at = crud.get_app_setting(db, "runtime.llm_last_call_at")
    last_err = crud.get_app_setting(db, "runtime.llm_last_call_error")

    return LlmStatus(
        provider=settings.llm_provider or "",
        model=settings.llm_model or "",
        base_url=settings.llm_base_url or "",
        api_key_masked=_preview_key(settings.llm_api_key),
        last_call_status=last_status,
        last_call_at=last_at,
        last_error=last_err,
    )


@router.get("/probes", response_model=HealthProbesResponse)
def list_probes(db: Session = Depends(_db)) -> HealthProbesResponse:
    rows = crud.list_service_probes(db)
    items = [ServiceProbeInfo(**r) for r in rows]
    # Make sure all four services appear in the response even if a probe never
    # ran yet — UI can render a placeholder LED rather than disappear.
    seen = {item.service for item in items}
    placeholder_at = datetime.now(timezone.utc).isoformat()
    for missing in ("twikit", "openai", "bark", "lark"):
        if missing not in seen:
            items.append(
                ServiceProbeInfo(
                    service=missing,
                    status="unknown",
                    checked_at=placeholder_at,
                )
            )
    return HealthProbesResponse(items=sorted(items, key=lambda x: x.service))
