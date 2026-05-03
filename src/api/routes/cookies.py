"""Cookie management — status, automated extraction via Brave, login verify."""

from __future__ import annotations

import asyncio
import json
import platform
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from src.api.schemas import CookieActionResponse, CookieStatus
from src.auth import (
    REQUIRED_COOKIES,
    create_client,
    extract_cookies_with_brave,
    _coerce_cookie_name_map,
)
from src.config import settings, log
from src.db import crud
from src.db.engine import get_db

router = APIRouter(prefix="/cookies", tags=["cookies"])

_EXTRACT_RUNNING_KEY = "runtime.cookie_extract_running"
_EXTRACT_AT_KEY = "runtime.cookie_extracted_at"
_EXTRACT_ERROR_KEY = "runtime.cookie_extract_error"
_VERIFY_AT_KEY = "runtime.cookie_verified_at"
_VERIFY_STATUS_KEY = "runtime.cookie_verify_status"
_VERIFY_ERROR_KEY = "runtime.cookie_verify_error"


def _db():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


def _build_status(db: Session) -> CookieStatus:
    cookie_path = settings.cookie_full_path
    exists = cookie_path.exists()
    has_required = False
    cookie_count = 0
    auth_token_preview: str | None = None

    if exists:
        try:
            with cookie_path.open("r", encoding="utf-8") as fh:
                raw = json.load(fh)
            mapping = _coerce_cookie_name_map(raw)
            cookie_count = len(mapping)
            has_required = all(k in mapping and mapping[k] for k in REQUIRED_COOKIES)
            auth_token = mapping.get("auth_token") or ""
            if auth_token and len(auth_token) >= 12:
                auth_token_preview = f"{auth_token[:8]}...{auth_token[-4:]}"
        except Exception as exc:
            log.warning(f"[cookies] Failed to read {cookie_path}: {exc}")

    extract_supported = platform.system() in ("Darwin", "Linux")

    return CookieStatus(
        cookie_path=str(cookie_path),
        exists=exists,
        has_required=has_required,
        cookie_count=cookie_count,
        auth_token_preview=auth_token_preview,
        last_verified_at=crud.get_app_setting(db, _VERIFY_AT_KEY),
        last_verified_status=crud.get_app_setting(db, _VERIFY_STATUS_KEY),
        last_extracted_at=crud.get_app_setting(db, _EXTRACT_AT_KEY),
        extract_running=crud.get_app_setting(db, _EXTRACT_RUNNING_KEY) == "1",
        extract_supported=extract_supported,
        extract_error=crud.get_app_setting(db, _EXTRACT_ERROR_KEY),
    )


@router.get("/status", response_model=CookieStatus)
def get_status(db: Session = Depends(_db)) -> CookieStatus:
    return _build_status(db)


async def _run_extract() -> None:
    """Background task wrapper around extract_cookies_with_brave."""
    db = get_db()
    try:
        crud.set_app_setting(db, _EXTRACT_RUNNING_KEY, "1")
        crud.set_app_setting(db, _EXTRACT_ERROR_KEY, "")
    finally:
        db.close()

    error_message = ""
    try:
        await extract_cookies_with_brave()
    except Exception as exc:
        error_message = str(exc)[:300]
        log.warning(f"[cookies] extract failed: {error_message}")

    db = get_db()
    try:
        crud.set_app_setting(db, _EXTRACT_RUNNING_KEY, "0")
        crud.set_app_setting(db, _EXTRACT_ERROR_KEY, error_message)
        if not error_message:
            crud.set_app_setting(
                db, _EXTRACT_AT_KEY, datetime.now(timezone.utc).isoformat()
            )
    finally:
        db.close()


@router.post("/extract", response_model=CookieActionResponse)
def trigger_extract(
    background_tasks: BackgroundTasks,
    db: Session = Depends(_db),
) -> CookieActionResponse:
    if platform.system() not in ("Darwin", "Linux"):
        return CookieActionResponse(
            status="error",
            detail=f"Brave extraction is not supported on {platform.system()}",
            cookie=_build_status(db),
        )

    if crud.get_app_setting(db, _EXTRACT_RUNNING_KEY) == "1":
        return CookieActionResponse(
            status="error",
            detail="An extraction is already in progress",
            cookie=_build_status(db),
        )

    background_tasks.add_task(asyncio.create_task, _run_extract())
    # Mark running immediately so the next status poll is accurate.
    crud.set_app_setting(db, _EXTRACT_RUNNING_KEY, "1")
    crud.set_app_setting(db, _EXTRACT_ERROR_KEY, "")
    return CookieActionResponse(
        status="started", detail="Extraction running in background", cookie=_build_status(db)
    )


@router.post("/verify", response_model=CookieActionResponse)
async def verify_session(db: Session = Depends(_db)) -> CookieActionResponse:
    """Replay create_client() once to confirm the cached cookies still work."""
    error_message = ""
    try:
        client = await create_client()
        me = await client.user()
        log.info(f"[cookies] verify ok — @{me.screen_name}")
    except Exception as exc:
        error_message = str(exc)[:300]
        log.warning(f"[cookies] verify failed: {error_message}")

    now_iso = datetime.now(timezone.utc).isoformat()
    crud.set_app_setting(db, _VERIFY_AT_KEY, now_iso)
    crud.set_app_setting(db, _VERIFY_STATUS_KEY, "error" if error_message else "ok")
    crud.set_app_setting(db, _VERIFY_ERROR_KEY, error_message)

    return CookieActionResponse(
        status="error" if error_message else "ok",
        detail=error_message or "session verified",
        cookie=_build_status(db),
    )
