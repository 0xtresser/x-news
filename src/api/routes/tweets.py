"""API routes for analyzed tweets."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.db.engine import get_db
from src.db import crud
from src.api.schemas import TweetRepliesResponse, TweetsResponse

router = APIRouter(prefix="/tweets", tags=["tweets"])

TIME_PRESETS = {"1h": 1, "4h": 4, "12h": 12, "1d": 24, "7d": 168}


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=TweetsResponse)
def list_tweets(
    time: str | None = Query(None, description="Time preset: 1h, 4h, 12h, 1d, 7d"),
    min_importance: float | None = Query(None, ge=0, le=10),
    min_info_value: float | None = Query(None, ge=0, le=10),
    min_invest_value: float | None = Query(None, ge=0, le=10),
    category: str | None = Query(None),
    source: str | None = Query(None),
    topic: int | None = Query(None, description="Topic ID for keyword filtering"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(_db_session),
):
    hours = TIME_PRESETS.get(time) if time else None
    items, total = crud.query_tweets_analyzed(
        db,
        hours=hours,
        min_importance=min_importance,
        min_info_value=min_info_value,
        min_invest_value=min_invest_value,
        category=category,
        source=source,
        topic_id=topic,
        limit=limit,
        offset=offset,
    )
    return TweetsResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/{tweet_id}/replies", response_model=TweetRepliesResponse)
async def get_tweet_replies(tweet_id: str):
    from src.api.app import _get_twitter_client
    from src.twitter import fetch_tweet_replies
    from src.ai_analyzer import translate_replies

    client = _get_twitter_client()
    if client is None:
        raise HTTPException(503, "Twitter client not available")

    replies = await fetch_tweet_replies(client, tweet_id, limit=5)
    replies = await translate_replies(replies)
    return TweetRepliesResponse(tweet_id=tweet_id, replies=replies)
