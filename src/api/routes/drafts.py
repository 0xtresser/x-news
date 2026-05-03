"""API routes for AI-generated tweet drafts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.config import log
from src.db.engine import get_db
from src.db import crud
from src.api.schemas import (
    TweetDraftEditPayload,
    TweetDraftInfo,
    TweetDraftPublishResponse,
    TweetDraftsResponse,
)

router = APIRouter(prefix="/drafts", tags=["drafts"])

TIME_PRESETS = {"1h": 1, "4h": 4, "12h": 12, "1d": 24, "7d": 168}


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=TweetDraftsResponse)
def list_drafts(
    time: str | None = Query(None, description="Time preset: 1h, 4h, 12h, 1d, 7d"),
    topic: int | None = Query(None, description="Topic ID for keyword filtering"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(_db_session),
):
    hours = TIME_PRESETS.get(time) if time else None
    items, total = crud.query_tweet_drafts(
        db,
        hours=hours,
        topic_id=topic,
        limit=limit,
        offset=offset,
    )
    return TweetDraftsResponse(total=total, limit=limit, offset=offset, items=items)


@router.put("/{draft_id}", response_model=TweetDraftInfo)
def edit_draft(
    draft_id: int,
    payload: TweetDraftEditPayload,
    db: Session = Depends(_db_session),
) -> TweetDraftInfo:
    draft = crud.update_draft_content(
        db, draft_id, content=payload.content, title=payload.title
    )
    if draft is None:
        raise HTTPException(status_code=404, detail="draft not found")
    return TweetDraftInfo(**crud._serialize_draft(draft))


@router.post("/{draft_id}/publish", response_model=TweetDraftPublishResponse)
async def publish_draft(
    draft_id: int,
    db: Session = Depends(_db_session),
) -> TweetDraftPublishResponse:
    draft = crud.get_draft(db, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="draft not found")
    if draft.published_at:
        raise HTTPException(status_code=409, detail="draft already published")

    text = (draft.content or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="draft content is empty")
    # Long drafts go via X Premium "note tweet" (Article); twikit exposes this
    # via `is_note_tweet=True`. Standard 280-char tweets keep the default path.
    is_note = len(text) > 280

    from src.api.app import _get_twitter_client

    client = _get_twitter_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Twitter client is not initialised")

    try:
        tweet = await client.create_tweet(text, is_note_tweet=is_note)
    except Exception as exc:
        log.warning(f"[drafts] publish failed (is_note={is_note}, len={len(text)}): {exc}")
        return TweetDraftPublishResponse(
            ok=False,
            draft=TweetDraftInfo(**crud._serialize_draft(draft)),
            error=str(exc)[:300],
        )

    tweet_id = str(getattr(tweet, "id", "") or "")
    user = getattr(tweet, "user", None)
    handle = getattr(user, "screen_name", None) if user else None
    url = (
        f"https://x.com/{handle}/status/{tweet_id}"
        if (tweet_id and handle)
        else f"https://x.com/i/web/status/{tweet_id}"
        if tweet_id
        else ""
    )
    updated = crud.mark_draft_published(db, draft_id, tweet_id=tweet_id, url=url)
    return TweetDraftPublishResponse(
        ok=True,
        draft=TweetDraftInfo(**crud._serialize_draft(updated or draft)),
    )
