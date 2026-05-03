"""API routes for events/hotspots."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.db.engine import get_db
from src.db import crud
from src.api.schemas import (
    EventDetailResponse,
    EventInfo,
    EventsResponse,
    TweetDetailForEvent,
)

router = APIRouter(prefix="/events", tags=["events"])


# Map time presets to hours
TIME_PRESETS = {"1h": 1, "4h": 4, "12h": 12, "1d": 24, "7d": 168}


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=EventsResponse)
def list_events(
    time: str | None = Query(None, description="Time preset: 1h, 4h, 12h, 1d, 7d"),
    min_hotness: float | None = Query(None, ge=0, le=10),
    min_invest: float | None = Query(None, ge=0, le=10),
    domain: str | None = Query(None),
    active_only: bool = Query(True),
    pushed_only: bool = Query(False),
    topic: int | None = Query(None, description="Topic ID for keyword filtering"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(_db_session),
):
    hours = TIME_PRESETS.get(time) if time else None
    items, total = crud.query_events(
        db,
        hours=hours,
        min_hotness=min_hotness,
        min_invest_relevance=min_invest,
        domain=domain,
        active_only=active_only,
        pushed_only=pushed_only,
        topic_id=topic,
        limit=limit,
        offset=offset,
    )
    event_items: list[EventInfo] = [EventInfo.model_validate(item) for item in items]
    return EventsResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=event_items,
    )


@router.get("/{event_id}/detail", response_model=EventDetailResponse)
async def get_event_detail(
    event_id: int,
    db: Session = Depends(_db_session),
):
    data = crud.get_event_with_tweets(db, event_id)
    if data is None:
        raise HTTPException(404, "Event not found")

    tweets_with_replies: list[TweetDetailForEvent] = []
    for td in data["tweets"]:
        tweets_with_replies.append(
            TweetDetailForEvent.model_validate({"tweet": td, "replies": []})
        )

    return EventDetailResponse(
        event=EventInfo.model_validate(data["event"]),
        tweets=tweets_with_replies,
    )
