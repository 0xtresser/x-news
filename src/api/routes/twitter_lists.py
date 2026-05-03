"""Twitter Lists — show owned lists, count recent tweets per list, and toggle
the per-list inclusion in the SCAN_LIST_IDS scanner setting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from src.config import settings, log
from src.db import crud
from src.db.engine import get_db
from src.db.models import Tweet
from src.runtime_config import RuntimeUpdatePayload, apply_runtime_updates


router = APIRouter(prefix="/twitter-lists", tags=["twitter-lists"])


class TwitterListInfo(BaseModel):
    id: str
    name: str
    description: str = ""
    mode: str = ""
    member_count: int = 0
    recent_tweet_count_24h: int = 0
    in_scan: bool


class TwitterListsResponse(BaseModel):
    items: list[TwitterListInfo]
    scan_list_ids: list[str]


class TwitterListToggle(BaseModel):
    include: bool


def _db():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


def _list_recent_counts(db: Session, list_ids: list[str]) -> dict[str, int]:
    """Tweets stored locally with `source = list:<id>` in the last 24h."""
    if not list_ids:
        return {}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = (
        db.query(Tweet.source, func.count(Tweet.id))
        .filter(
            Tweet.first_seen_at >= cutoff,
            Tweet.source.in_([f"list:{x}" for x in list_ids]),
        )
        .group_by(Tweet.source)
        .all()
    )
    return {src.split(":", 1)[1]: int(cnt) for src, cnt in rows}


@router.get("", response_model=TwitterListsResponse)
async def list_twitter_lists(db: Session = Depends(_db)) -> TwitterListsResponse:
    from src.api.app import _get_twitter_client

    client = _get_twitter_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Twitter client is not initialised")
    try:
        result = await client.get_lists()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"twikit get_lists failed: {exc}") from exc

    lists = list(result)
    list_ids = [str(getattr(li, "id", "")) for li in lists]
    counts = _list_recent_counts(db, [lid for lid in list_ids if lid])

    in_scan = set(settings.scan_list_ids or [])
    items: list[TwitterListInfo] = []
    for li in lists:
        lid = str(getattr(li, "id", "") or "")
        if not lid:
            continue
        items.append(
            TwitterListInfo(
                id=lid,
                name=str(getattr(li, "name", "") or ""),
                description=str(getattr(li, "description", "") or ""),
                mode=str(getattr(li, "mode", "") or ""),
                member_count=int(getattr(li, "member_count", 0) or 0),
                recent_tweet_count_24h=counts.get(lid, 0),
                in_scan=lid in in_scan,
            )
        )
    return TwitterListsResponse(
        items=items, scan_list_ids=list(settings.scan_list_ids or [])
    )


@router.put("/{list_id}/scan", response_model=TwitterListsResponse)
async def toggle_scan_inclusion(
    list_id: str,
    payload: TwitterListToggle,
    db: Session = Depends(_db),
) -> TwitterListsResponse:
    """Add/remove the list ID from the scanner's SCAN_LIST_IDS via .env."""
    current = list(settings.scan_list_ids or [])
    if payload.include:
        if list_id not in current:
            current.append(list_id)
    else:
        current = [x for x in current if x != list_id]

    try:
        apply_runtime_updates(RuntimeUpdatePayload(scan_list_ids=current))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    log.info(f"[twitter-lists] scan_list_ids -> {current}")
    return await list_twitter_lists(db)
