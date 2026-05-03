"""CRUD operations for x-news database."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import String, and_, cast, desc, exists, func, or_
from sqlalchemy.orm import Session, selectinload

from src.config import settings
from src.db.models import (
    AppSetting,
    Event,
    KolProfile,
    PushHistory,
    ScanRun,
    ServiceProbe,
    Topic,
    Tweet,
    TweetAnalysis,
    TweetDraft,
    TweetMetricSnapshot,
    event_tweets,
)


def _coerce_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _as_db_naive_utc(value: datetime) -> datetime:
    """Normalize datetimes for SQLite comparisons.

    SQLite returns DATETIME columns as offset-naive values in this app. Some
    fallback boundaries are created as timezone-aware UTC values, so normalize
    all scan-run window comparisons to naive UTC before comparing in Python or
    binding query parameters.
    """
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Scan runs
# ---------------------------------------------------------------------------


def create_scan_run(
    db: Session,
    scan_type: str,
    source_detail: str | None = None,
) -> ScanRun:
    run = ScanRun(
        scan_type=scan_type,
        source_detail=source_detail,
        status="running",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def complete_scan_run(
    db: Session,
    run: ScanRun,
    tweets_found: int = 0,
    events_identified: int = 0,
    error_message: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    run = db.merge(run)
    run.completed_at = datetime.now(timezone.utc)
    run.tweets_found = tweets_found
    run.events_identified = events_identified
    run.status = "failed" if error_message else "completed"
    run.error_message = error_message
    if metadata is not None:
        run.metadata_json = json.dumps(metadata, ensure_ascii=False)
    db.commit()


# ---------------------------------------------------------------------------
# Tweets — upsert (insert or update engagement counts)
# ---------------------------------------------------------------------------


def upsert_tweet(db: Session, tweet_dict: dict[str, Any]) -> Tweet:
    """Insert a tweet or update engagement metrics if it already exists."""
    tweet_id = str(tweet_dict["id"])
    existing = db.get(Tweet, tweet_id)

    created_at = None
    if tweet_dict.get("created_at"):
        try:
            created_at = datetime.fromisoformat(tweet_dict["created_at"])
        except (ValueError, TypeError):
            pass

    now = datetime.now(timezone.utc)
    likes = _coerce_int(tweet_dict.get("likes", 0))
    retweets = _coerce_int(tweet_dict.get("retweets", 0))
    replies = _coerce_int(tweet_dict.get("replies", 0))
    views = _coerce_int(tweet_dict.get("views", 0))
    quote_count = _coerce_int(tweet_dict.get("quote_count", 0))
    bookmark_count = _coerce_int(tweet_dict.get("bookmark_count", 0))

    if existing:
        # Update engagement (may have changed since last seen)
        existing.likes = max(existing.likes or 0, likes)
        existing.retweets = max(existing.retweets or 0, retweets)
        existing.replies = max(existing.replies or 0, replies)
        existing.views = max(existing.views or 0, views)
        existing.quote_count = max(existing.quote_count or 0, quote_count)
        existing.bookmark_count = max(existing.bookmark_count or 0, bookmark_count)
        existing.last_seen_at = now
        existing.seen_count = (existing.seen_count or 1) + 1
        db.commit()
        return existing

    tweet = Tweet(
        id=tweet_id,
        source=tweet_dict.get("source", "unknown"),
        author=tweet_dict.get("author", "unknown"),
        author_id=tweet_dict.get("author_id"),
        author_name=tweet_dict.get("author_name"),
        text=tweet_dict.get("text", ""),
        created_at=created_at,
        likes=likes,
        retweets=retweets,
        replies=replies,
        views=views,
        quote_count=quote_count,
        bookmark_count=bookmark_count,
        is_retweet=tweet_dict.get("is_retweet", False),
        is_quote=tweet_dict.get("is_quote", False),
        url=tweet_dict.get("url"),
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(tweet)
    db.commit()
    db.refresh(tweet)
    return tweet


def record_tweet_metric_snapshot(
    db: Session,
    tweet_dict: dict[str, Any],
    *,
    scan_run_id: int | None = None,
) -> TweetMetricSnapshot | None:
    """Record one scan-time metric observation for trend/history views."""
    tweet_id = str(tweet_dict.get("id", ""))
    if not tweet_id or db.get(Tweet, tweet_id) is None:
        return None

    snapshot = TweetMetricSnapshot(
        tweet_id=tweet_id,
        scan_run_id=scan_run_id,
        source=str(tweet_dict.get("source") or ""),
        source_detail=tweet_dict.get("source_detail"),
        likes=_coerce_int(tweet_dict.get("likes", 0)),
        retweets=_coerce_int(tweet_dict.get("retweets", 0)),
        replies=_coerce_int(tweet_dict.get("replies", 0)),
        views=_coerce_int(tweet_dict.get("views", 0)),
        quote_count=_coerce_int(tweet_dict.get("quote_count", 0)),
        bookmark_count=_coerce_int(tweet_dict.get("bookmark_count", 0)),
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot


def upsert_tweets_batch(
    db: Session,
    tweet_dicts: list[dict[str, Any]],
    *,
    scan_run_id: int | None = None,
) -> list[Tweet]:
    """Upsert multiple tweets efficiently."""
    results = []
    for td in tweet_dicts:
        results.append(upsert_tweet(db, td))
        record_tweet_metric_snapshot(db, td, scan_run_id=scan_run_id)
    return results


# ---------------------------------------------------------------------------
# Tweet analyses
# ---------------------------------------------------------------------------


def store_tweet_analysis(
    db: Session,
    tweet_id: str,
    analysis: dict[str, Any],
    scan_run_id: int | None = None,
) -> TweetAnalysis:
    ta = TweetAnalysis(
        tweet_id=tweet_id,
        scan_run_id=scan_run_id,
        category=analysis.get("category"),
        importance=float(analysis.get("importance", 0)),
        info_value=float(analysis.get("info_value", 0)),
        invest_value=float(analysis.get("invest_value", 0)),
        summary=analysis.get("summary"),
        summary_en=analysis.get("summary_en"),
        reasoning=analysis.get("reasoning"),
        reasoning_en=analysis.get("reasoning_en"),
    )
    db.add(ta)
    db.commit()
    db.refresh(ta)
    return ta


def store_tweet_analyses_batch(
    db: Session,
    analyses: list[dict[str, Any]],
    scan_run_id: int | None = None,
) -> list[TweetAnalysis]:
    results = []
    for a in analyses:
        tweet_id = str(a.get("tweet_id", ""))
        if not tweet_id:
            continue
        tweet = db.get(Tweet, tweet_id)
        if tweet is None:
            continue
        text_zh = a.get("text_zh")
        if text_zh and isinstance(text_zh, str) and text_zh.strip():
            tweet.text_zh = text_zh.strip()
            db.commit()
        results.append(store_tweet_analysis(db, tweet_id, a, scan_run_id))
    return results


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def upsert_event(
    db: Session,
    event_data: dict[str, Any],
    tweet_ids: list[str] | None = None,
    scan_run_id: int | None = None,
) -> Event:
    """Insert a new event or merge into an existing one with the same name."""
    event_name = event_data.get("event_name", "未知事件")
    now = datetime.now(timezone.utc)

    # Try to find existing active event with same name
    existing = (
        db.query(Event)
        .filter(Event.event_name == event_name, Event.is_active == True)
        .first()
    )

    if existing:
        # Merge: take higher hotness, update summary if new is better
        new_hotness = float(event_data.get("hotness", 0))
        if new_hotness > existing.base_hotness:
            existing.base_hotness = new_hotness
            existing.effective_hotness = new_hotness
            existing.summary = event_data.get("summary", existing.summary)
            existing.summary_en = event_data.get("summary_en", existing.summary_en)
            existing.action_hint = event_data.get("action_hint", existing.action_hint)
            existing.action_hint_en = event_data.get(
                "action_hint_en", existing.action_hint_en
            )
            existing.event_name_en = event_data.get(
                "event_name_en", existing.event_name_en
            )
        existing.last_updated_at = now
        existing.invest_relevance = max(
            existing.invest_relevance or 0,
            float(event_data.get("invest_relevance", 0)),
        )
        existing.scan_run_id = scan_run_id
        event = existing
    else:
        event = Event(
            event_name=event_name,
            event_name_en=event_data.get("event_name_en"),
            domain=event_data.get("domain"),
            base_hotness=float(event_data.get("hotness", 0)),
            effective_hotness=float(event_data.get("hotness", 0)),
            invest_relevance=float(event_data.get("invest_relevance", 0)),
            summary=event_data.get("summary"),
            summary_en=event_data.get("summary_en"),
            action_hint=event_data.get("action_hint"),
            action_hint_en=event_data.get("action_hint_en"),
            first_seen_at=now,
            last_updated_at=now,
            scan_run_id=scan_run_id,
        )
        db.add(event)
        db.flush()  # Get ID before adding tweet associations

    # Link tweets
    if tweet_ids:
        for tid in tweet_ids:
            tweet = db.get(Tweet, str(tid))
            if tweet and tweet not in event.tweets:
                event.tweets.append(tweet)

    db.commit()
    db.refresh(event)
    return event


def store_events_batch(
    db: Session,
    events_data: list[dict[str, Any]],
    scan_run_id: int | None = None,
) -> list[Event]:
    results = []
    for ed in events_data:
        tweet_ids = ed.get("tweet_ids", [])
        results.append(upsert_event(db, ed, tweet_ids, scan_run_id))
    return results


# ---------------------------------------------------------------------------
# KOL profiles
# ---------------------------------------------------------------------------


def store_kol_evaluation(
    db: Session,
    evaluation: dict[str, Any],
    event_id: int | None = None,
    scan_run_id: int | None = None,
) -> KolProfile:
    topics = evaluation.get("primary_topics", [])
    topics_json = (
        json.dumps(topics, ensure_ascii=False)
        if isinstance(topics, list)
        else str(topics)
    )

    kol = KolProfile(
        screen_name=evaluation.get("screen_name", "unknown"),
        event_id=event_id,
        overall_score=float(evaluation.get("overall_score", 0)),
        consistency_score=float(evaluation.get("consistency_score", 0)),
        depth_score=float(evaluation.get("depth_score", 0)),
        signal_noise_ratio=evaluation.get("signal_noise_ratio"),
        primary_topics=topics_json,
        recommendation=evaluation.get("recommendation"),
        reasoning=evaluation.get("reasoning"),
        reasoning_en=evaluation.get("reasoning_en"),
        tweet_count_analyzed=int(evaluation.get("tweet_count", 0)),
        scan_run_id=scan_run_id,
    )
    db.add(kol)
    db.commit()
    db.refresh(kol)
    return kol


def cleanup_expired_data(db: Session, retention_days: int) -> dict[str, int]:
    cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(
        days=retention_days
    )

    removed = {
        "tweet_analyses": 0,
        "kols": 0,
        "events": 0,
        "scan_runs": 0,
        "tweets": 0,
        "tweet_drafts": 0,
    }

    stale_analyses = (
        db.query(TweetAnalysis).filter(TweetAnalysis.analyzed_at < cutoff).all()
    )
    for analysis in stale_analyses:
        db.delete(analysis)
    removed["tweet_analyses"] = len(stale_analyses)

    stale_kols = db.query(KolProfile).filter(KolProfile.evaluated_at < cutoff).all()
    for kol in stale_kols:
        db.delete(kol)
    removed["kols"] = len(stale_kols)

    stale_events = db.query(Event).filter(Event.last_updated_at < cutoff).all()
    for event in stale_events:
        db.delete(event)
    removed["events"] = len(stale_events)

    stale_scan_runs = db.query(ScanRun).filter(ScanRun.started_at < cutoff).all()
    for scan_run in stale_scan_runs:
        db.delete(scan_run)
    removed["scan_runs"] = len(stale_scan_runs)

    stale_tweets = db.query(Tweet).filter(Tweet.last_seen_at < cutoff).all()
    for tweet in stale_tweets:
        db.delete(tweet)
    removed["tweets"] = len(stale_tweets)

    stale_drafts = db.query(TweetDraft).filter(TweetDraft.generated_at < cutoff).all()
    for draft in stale_drafts:
        db.delete(draft)
    removed["tweet_drafts"] = len(stale_drafts)

    db.commit()
    return removed


# ---------------------------------------------------------------------------
# Query helpers — for API endpoints
# ---------------------------------------------------------------------------


def query_tweets_analyzed(
    db: Session,
    *,
    hours: float | None = None,
    min_importance: float | None = None,
    min_info_value: float | None = None,
    min_invest_value: float | None = None,
    category: str | None = None,
    source: str | None = None,
    topic_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Query tweets with their latest analysis, supporting filters.

    Returns (results, total_count).
    """
    from sqlalchemy.orm import aliased

    # Subquery: latest analysis per tweet
    latest_analysis = (
        db.query(
            TweetAnalysis.tweet_id,
            func.max(TweetAnalysis.id).label("max_id"),
        )
        .group_by(TweetAnalysis.tweet_id)
        .subquery()
    )

    query = (
        db.query(Tweet, TweetAnalysis)
        .join(latest_analysis, Tweet.id == latest_analysis.c.tweet_id)
        .join(TweetAnalysis, TweetAnalysis.id == latest_analysis.c.max_id)
    )

    # Apply filters
    filters = []
    if hours is not None:
        cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(
            hours=hours
        )
        filters.append(Tweet.created_at >= cutoff)
    if min_importance is not None:
        filters.append(TweetAnalysis.importance >= min_importance)
    if min_info_value is not None:
        filters.append(TweetAnalysis.info_value >= min_info_value)
    if min_invest_value is not None:
        filters.append(TweetAnalysis.invest_value >= min_invest_value)
    if category:
        filters.append(TweetAnalysis.category == category)
    if source:
        filters.append(Tweet.source == source)

    if topic_id is not None:
        keywords = _get_topic_keywords(db, topic_id)
        if keywords:
            topic_filter = _build_keyword_filters(keywords, Tweet.text)
            if topic_filter is not None:
                filters.append(topic_filter)

    if filters:
        query = query.filter(and_(*filters))

    total = query.count()
    rows = (
        query.order_by(desc(TweetAnalysis.importance)).offset(offset).limit(limit).all()
    )

    results = []
    for tweet, analysis in rows:
        results.append(
            {
                "tweet": {
                    "id": tweet.id,
                    "author": tweet.author,
                    "author_name": tweet.author_name,
                    "text": tweet.text,
                    "created_at": tweet.created_at.isoformat()
                    if tweet.created_at
                    else None,
                    "likes": tweet.likes,
                    "retweets": tweet.retweets,
                    "replies": tweet.replies,
                    "views": tweet.views,
                    "quote_count": tweet.quote_count or 0,
                    "bookmark_count": tweet.bookmark_count or 0,
                    "url": tweet.url,
                    "source": tweet.source,
                    "is_retweet": tweet.is_retweet,
                    "is_quote": tweet.is_quote,
                },
                "analysis": {
                    "category": analysis.category,
                    "importance": analysis.importance,
                    "info_value": analysis.info_value,
                    "invest_value": analysis.invest_value,
                    "summary": analysis.summary,
                    "summary_en": analysis.summary_en,
                    "reasoning": analysis.reasoning,
                    "reasoning_en": analysis.reasoning_en,
                    "analyzed_at": analysis.analyzed_at.isoformat()
                    if analysis.analyzed_at
                    else None,
                },
            }
        )

    return results, total


def query_events(
    db: Session,
    *,
    hours: float | None = None,
    min_hotness: float | None = None,
    min_invest_relevance: float | None = None,
    domain: str | None = None,
    active_only: bool = True,
    pushed_only: bool = False,
    topic_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Query events with filters. Returns (results, total_count)."""
    query = db.query(Event)

    filters = []
    if hours is not None:
        cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(
            hours=hours
        )
        filters.append(Event.first_seen_at >= cutoff)
    if min_hotness is not None:
        filters.append(Event.effective_hotness >= min_hotness)
    if min_invest_relevance is not None:
        filters.append(Event.invest_relevance >= min_invest_relevance)
    if domain:
        filters.append(Event.domain == domain)
    if active_only:
        filters.append(Event.is_active == True)
    if pushed_only:
        filters.append(
            exists()
            .where(PushHistory.subject_type == "event")
            .where(PushHistory.subject_id == cast(Event.id, String))
        )

    if topic_id is not None:
        keywords = _get_topic_keywords(db, topic_id)
        if keywords:
            topic_filter = _build_keyword_filters(
                keywords, Event.event_name, Event.summary
            )
            if topic_filter is not None:
                filters.append(topic_filter)

    if filters:
        query = query.filter(and_(*filters))

    total = query.count()
    rows = (
        query.options(selectinload(Event.tweets))
        .order_by(desc(Event.last_updated_at), desc(Event.id))
        .offset(offset)
        .limit(limit)
        .all()
    )

    push_by_event_id: dict[str, dict[str, Any]] = {}
    event_ids = [str(ev.id) for ev in rows]
    if event_ids:
        push_rows = (
            db.query(PushHistory)
            .filter(
                PushHistory.subject_type == "event",
                PushHistory.subject_id.in_(event_ids),
            )
            .order_by(PushHistory.level.asc(), PushHistory.pushed_at.desc())
            .all()
        )
        for push in push_rows:
            current = push_by_event_id.get(push.subject_id)
            if current is None or push.level < current["level"]:
                push_by_event_id[push.subject_id] = {
                    "level": push.level,
                    "pushed_at": push.pushed_at.isoformat()
                    if push.pushed_at
                    else None,
                    "score_at_push": push.score_at_push,
                }

    results = []
    for ev in rows:
        push_info = push_by_event_id.get(str(ev.id))
        tweet_count = len(ev.tweets) if ev.tweets else 0
        # Find top KOLs for this event
        kol_authors = set()
        total_likes = 0
        total_retweets = 0
        tweet_urls: list[str] = []
        for t in ev.tweets or []:
            if t.author:
                kol_authors.add(t.author)
            total_likes += t.likes or 0
            total_retweets += t.retweets or 0
            if t.url:
                tweet_urls.append(t.url)
            elif t.id and t.author:
                tweet_urls.append(f"https://x.com/{t.author}/status/{t.id}")

        results.append(
            {
                "id": ev.id,
                "event_name": ev.event_name,
                "event_name_en": ev.event_name_en,
                "domain": ev.domain,
                "base_hotness": ev.base_hotness,
                "effective_hotness": ev.effective_hotness,
                "invest_relevance": ev.invest_relevance,
                "summary": ev.summary,
                "summary_en": ev.summary_en,
                "action_hint": ev.action_hint,
                "action_hint_en": ev.action_hint_en,
                "first_seen_at": ev.first_seen_at.isoformat()
                if ev.first_seen_at
                else None,
                "last_updated_at": ev.last_updated_at.isoformat()
                if ev.last_updated_at
                else None,
                "tweet_count": tweet_count,
                "total_likes": total_likes,
                "total_retweets": total_retweets,
                "pushed_to_bark": push_info is not None,
                "bark_push_level": push_info["level"] if push_info else None,
                "bark_pushed_at": push_info["pushed_at"] if push_info else None,
                "bark_score_at_push": push_info["score_at_push"]
                if push_info
                else None,
                "kol_authors": sorted(kol_authors)[:10],  # top 10 KOLs
                "tweet_urls": tweet_urls[:20],  # top 20 source tweets
            }
        )

    return results, total


def get_event_with_tweets(
    db: Session,
    event_id: int,
    max_tweets: int = 5,
) -> dict[str, Any] | None:
    event = (
        db.query(Event)
        .options(selectinload(Event.tweets))
        .filter(Event.id == event_id)
        .first()
    )
    if event is None:
        return None

    push_rows = (
        db.query(PushHistory)
        .filter_by(subject_type="event", subject_id=str(event.id))
        .order_by(PushHistory.level.asc(), PushHistory.pushed_at.desc())
        .all()
    )
    top_push = push_rows[0] if push_rows else None

    tweet_count = len(event.tweets) if event.tweets else 0
    kol_authors: set[str] = set()
    total_likes = 0
    total_retweets = 0
    tweet_urls: list[str] = []
    tweet_rows: list[dict[str, Any]] = []

    sorted_tweets = sorted(
        event.tweets or [],
        key=lambda t: (t.likes or 0) + (t.retweets or 0),
        reverse=True,
    )

    for t in sorted_tweets:
        if t.author:
            kol_authors.add(t.author)
        total_likes += t.likes or 0
        total_retweets += t.retweets or 0
        url = t.url or (
            f"https://x.com/{t.author}/status/{t.id}" if t.id and t.author else ""
        )
        tweet_urls.append(url)
        if len(tweet_rows) < max_tweets:
            tweet_rows.append(
                {
                    "id": t.id,
                    "author": t.author or "",
                    "author_name": t.author_name or "",
                    "text": t.text or "",
                    "text_zh": t.text_zh or t.text or "",
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                    "likes": t.likes or 0,
                    "retweets": t.retweets or 0,
                    "replies": t.replies or 0,
                    "views": t.views or 0,
                    "quote_count": t.quote_count or 0,
                    "bookmark_count": t.bookmark_count or 0,
                    "url": url,
                    "source": t.source or "",
                    "is_retweet": bool(t.is_retweet),
                    "is_quote": bool(t.is_quote),
                }
            )

    event_info = {
        "id": event.id,
        "event_name": event.event_name,
        "event_name_en": event.event_name_en,
        "domain": event.domain,
        "base_hotness": event.base_hotness,
        "effective_hotness": event.effective_hotness,
        "invest_relevance": event.invest_relevance,
        "summary": event.summary,
        "summary_en": event.summary_en,
        "action_hint": event.action_hint,
        "action_hint_en": event.action_hint_en,
        "first_seen_at": event.first_seen_at.isoformat()
        if event.first_seen_at
        else None,
        "last_updated_at": event.last_updated_at.isoformat()
        if event.last_updated_at
        else None,
        "tweet_count": tweet_count,
        "total_likes": total_likes,
        "total_retweets": total_retweets,
        "pushed_to_bark": top_push is not None,
        "bark_push_level": top_push.level if top_push else None,
        "bark_pushed_at": top_push.pushed_at.isoformat()
        if top_push and top_push.pushed_at
        else None,
        "bark_score_at_push": top_push.score_at_push if top_push else None,
        "kol_authors": sorted(kol_authors)[:10],
        "tweet_urls": tweet_urls[:20],
    }

    return {"event": event_info, "tweets": tweet_rows}


def query_kols(
    db: Session,
    *,
    hours: float | None = None,
    min_overall_score: float | None = None,
    recommendation: str | None = None,
    topic_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Query KOL evaluations with filters. Returns (results, total_count)."""
    query = db.query(KolProfile)

    filters = []
    if hours is not None:
        cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(
            hours=hours
        )
        filters.append(KolProfile.evaluated_at >= cutoff)
    if min_overall_score is not None:
        filters.append(KolProfile.overall_score >= min_overall_score)
    if recommendation:
        filters.append(KolProfile.recommendation == recommendation)

    if topic_id is not None:
        keywords = _get_topic_keywords(db, topic_id)
        if keywords:
            topic_filter = _build_keyword_filters(
                keywords, KolProfile.primary_topics, KolProfile.reasoning
            )
            if topic_filter is not None:
                filters.append(topic_filter)

    if filters:
        query = query.filter(and_(*filters))

    total = query.count()
    rows = (
        query.order_by(desc(KolProfile.overall_score)).offset(offset).limit(limit).all()
    )

    results = []
    for kol in rows:
        topics = []
        if kol.primary_topics:
            try:
                topics = json.loads(kol.primary_topics)
            except (json.JSONDecodeError, TypeError):
                topics = [kol.primary_topics]

        event_name = None
        if kol.event_id and kol.event:
            event_name = kol.event.event_name

        results.append(
            {
                "id": kol.id,
                "screen_name": kol.screen_name,
                "overall_score": kol.overall_score,
                "consistency_score": kol.consistency_score,
                "depth_score": kol.depth_score,
                "signal_noise_ratio": kol.signal_noise_ratio,
                "primary_topics": topics,
                "recommendation": kol.recommendation,
                "reasoning": kol.reasoning,
                "reasoning_en": kol.reasoning_en,
                "tweet_count_analyzed": kol.tweet_count_analyzed,
                "evaluated_at": kol.evaluated_at.isoformat()
                if kol.evaluated_at
                else None,
                "event_name": event_name,
            }
        )

    return results, total


def get_dashboard_stats(db: Session) -> dict[str, Any]:
    """Get overview statistics for the dashboard."""
    now = datetime.now(timezone.utc)
    one_hour = now - __import__("datetime").timedelta(hours=1)
    one_day = now - __import__("datetime").timedelta(hours=24)

    total_tweets = db.query(func.count(Tweet.id)).scalar() or 0
    tweets_1h = (
        db.query(func.count(Tweet.id)).filter(Tweet.first_seen_at >= one_hour).scalar()
        or 0
    )
    tweets_24h = (
        db.query(func.count(Tweet.id)).filter(Tweet.first_seen_at >= one_day).scalar()
        or 0
    )

    active_events = (
        db.query(func.count(Event.id)).filter(Event.is_active == True).scalar() or 0
    )
    total_events = db.query(func.count(Event.id)).scalar() or 0

    total_kols = db.query(func.count(KolProfile.id)).scalar() or 0

    total_analyses = db.query(func.count(TweetAnalysis.id)).scalar() or 0

    # Latest scan
    latest_scan = db.query(ScanRun).order_by(desc(ScanRun.started_at)).first()

    return {
        "tweets": {"total": total_tweets, "last_1h": tweets_1h, "last_24h": tweets_24h},
        "events": {"active": active_events, "total": total_events},
        "kols": {"total": total_kols},
        "analyses": {"total": total_analyses},
        "latest_scan": {
            "started_at": latest_scan.started_at.isoformat() if latest_scan else None,
            "status": latest_scan.status if latest_scan else None,
            "scan_type": latest_scan.scan_type if latest_scan else None,
        }
        if latest_scan
        else None,
    }


# ---------------------------------------------------------------------------
# Tweet drafts
# ---------------------------------------------------------------------------


def store_tweet_draft(
    db: Session,
    event_id: int | None,
    event_name: str,
    title: str,
    content: str,
    source_summary: str | None = None,
    source_tweets: list[str] | None = None,
    llm_model: str | None = None,
    title_en: str | None = None,
    content_en: str | None = None,
    source_summary_en: str | None = None,
) -> Any:
    """Store a generated tweet draft."""
    from src.db.models import TweetDraft

    draft = TweetDraft(
        event_id=event_id,
        event_name=event_name,
        title=title,
        title_en=title_en,
        content=content,
        content_en=content_en,
        source_summary=source_summary,
        source_summary_en=source_summary_en,
        source_tweets=json.dumps(source_tweets or [], ensure_ascii=False),
        llm_model=llm_model,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def query_tweet_drafts(
    db: Session,
    *,
    hours: float | None = None,
    topic_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Query tweet drafts with optional time filter. Returns (results, total_count)."""
    query = db.query(TweetDraft)

    filters = []
    if hours is not None:
        cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(
            hours=hours
        )
        filters.append(TweetDraft.generated_at >= cutoff)

    if topic_id is not None:
        keywords = _get_topic_keywords(db, topic_id)
        if keywords:
            topic_filter = _build_keyword_filters(
                keywords, TweetDraft.event_name, TweetDraft.title, TweetDraft.content
            )
            if topic_filter is not None:
                filters.append(topic_filter)

    if filters:
        query = query.filter(and_(*filters))

    total = query.count()
    rows = (
        query.order_by(desc(TweetDraft.generated_at)).offset(offset).limit(limit).all()
    )

    results = []
    for d in rows:
        source_tweets_parsed: list[str] = []
        if d.source_tweets:
            try:
                source_tweets_parsed = json.loads(d.source_tweets)
            except (json.JSONDecodeError, TypeError):
                pass
        results.append(_serialize_draft(d, source_tweets_parsed))

    return results, total


def _serialize_draft(d: TweetDraft, source_tweets_parsed: list[str] | None = None) -> dict[str, Any]:
    if source_tweets_parsed is None:
        source_tweets_parsed = []
        if d.source_tweets:
            try:
                source_tweets_parsed = json.loads(d.source_tweets)
            except (json.JSONDecodeError, TypeError):
                source_tweets_parsed = []
    return {
        "id": d.id,
        "event_id": d.event_id,
        "event_name": d.event_name,
        "title": d.title,
        "title_en": d.title_en,
        "content": d.content,
        "content_en": d.content_en,
        "source_summary": d.source_summary,
        "source_summary_en": d.source_summary_en,
        "source_tweets": source_tweets_parsed,
        "generated_at": d.generated_at.isoformat() if d.generated_at else None,
        "llm_model": d.llm_model,
        "edited_at": d.edited_at.isoformat() if d.edited_at else None,
        "published_at": d.published_at.isoformat() if d.published_at else None,
        "published_tweet_id": d.published_tweet_id,
        "published_url": d.published_url,
    }


def get_draft(db: Session, draft_id: int) -> TweetDraft | None:
    return db.get(TweetDraft, draft_id)


def update_draft_content(
    db: Session, draft_id: int, *, content: str, title: str | None = None
) -> TweetDraft | None:
    draft = db.get(TweetDraft, draft_id)
    if draft is None:
        return None
    draft.content = content
    if title is not None:
        draft.title = title
    draft.edited_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(draft)
    return draft


def mark_draft_published(
    db: Session,
    draft_id: int,
    *,
    tweet_id: str,
    url: str,
) -> TweetDraft | None:
    draft = db.get(TweetDraft, draft_id)
    if draft is None:
        return None
    draft.published_at = datetime.now(timezone.utc)
    draft.published_tweet_id = tweet_id
    draft.published_url = url
    db.commit()
    db.refresh(draft)
    return draft


def get_drafted_event_ids(db: Session, hours: int = 24) -> set[int]:
    """Return event IDs that already have a draft within the given hours."""
    cutoff = datetime.now(timezone.utc) - __import__("datetime").timedelta(hours=hours)
    rows = (
        db.query(TweetDraft.event_id)
        .filter(
            TweetDraft.generated_at >= cutoff,
            TweetDraft.event_id.isnot(None),
        )
        .all()
    )
    return {r[0] for r in rows}


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------


_DEFAULT_TOPICS = [
    {"name": "HyperLiquid", "keywords": ["hyperliquid", "hype", "$hype"]},
    {"name": "OpenClaw", "keywords": ["openclaw", "claw", "$claw"]},
    {"name": "Polymarket", "keywords": ["polymarket", "poly", "$poly"]},
]


def ensure_default_topics(db: Session) -> None:
    """Seed default topics if the table is empty."""
    if db.query(Topic).count() > 0:
        return
    for td in _DEFAULT_TOPICS:
        topic = Topic(
            name=td["name"],
            keywords=json.dumps(td["keywords"], ensure_ascii=False),
        )
        db.add(topic)
    db.commit()


def create_topic(db: Session, name: str, keywords: list[str]) -> Topic:
    topic = Topic(
        name=name,
        keywords=json.dumps(keywords or [name.lower()], ensure_ascii=False),
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def list_topics(db: Session) -> list[dict[str, Any]]:
    rows = db.query(Topic).order_by(Topic.created_at).all()
    results = []
    for t in rows:
        kw: list[str] = []
        if t.keywords:
            try:
                kw = json.loads(t.keywords)
            except (json.JSONDecodeError, TypeError):
                kw = [str(t.keywords)]
        results.append(
            {
                "id": t.id,
                "name": t.name,
                "keywords": kw,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
        )
    return results


def delete_topic(db: Session, topic_id: int) -> bool:
    topic = db.get(Topic, topic_id)
    if not topic:
        return False
    db.delete(topic)
    db.commit()
    return True


def update_topic(
    db: Session,
    topic_id: int,
    *,
    name: str | None = None,
    keywords: list[str] | None = None,
) -> Topic | None:
    topic = db.get(Topic, topic_id)
    if topic is None:
        return None
    if name is not None and name.strip():
        topic.name = name.strip()
    if keywords is not None:
        cleaned = [str(k).strip() for k in keywords if str(k).strip()]
        topic.keywords = json.dumps(cleaned, ensure_ascii=False)
    db.commit()
    db.refresh(topic)
    return topic


def _get_topic_keywords(db: Session, topic_id: int) -> list[str]:
    topic = db.get(Topic, topic_id)
    if not topic or not topic.keywords:
        return []
    try:
        return json.loads(topic.keywords)
    except (json.JSONDecodeError, TypeError):
        return [str(topic.keywords)]


def _build_keyword_filters(keywords: list[str], *columns):
    """Build OR conditions: any keyword LIKE-matches any of the given columns."""
    conditions = []
    for kw in keywords:
        pattern = f"%{kw.lower()}%"
        for col in columns:
            conditions.append(func.lower(col).like(pattern))
    return or_(*conditions) if conditions else None


# ---------------------------------------------------------------------------
# Push history (Bark notification dedup)
# ---------------------------------------------------------------------------


def record_push(
    db: Session,
    subject_type: str,
    subject_id: str,
    level: int,
    score_at_push: float,
) -> PushHistory:
    """Record a Bark push; idempotent on (subject_type, subject_id, level).

    Returns the existing row when a same-level push was already recorded.
    """
    existing = (
        db.query(PushHistory)
        .filter_by(subject_type=subject_type, subject_id=subject_id, level=level)
        .first()
    )
    if existing is not None:
        return existing
    p = PushHistory(
        subject_type=subject_type,
        subject_id=subject_id,
        level=level,
        score_at_push=score_at_push,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def was_pushed_at_level(
    db: Session, subject_type: str, subject_id: str, level: int
) -> bool:
    """True if a push has already been recorded for this (subject, level)."""
    return (
        db.query(PushHistory)
        .filter_by(subject_type=subject_type, subject_id=subject_id, level=level)
        .first()
        is not None
    )


def get_analyses_after(db: Session, since: datetime) -> list[TweetAnalysis]:
    """Tweet analyses produced at or after `since` (UTC)."""
    return (
        db.query(TweetAnalysis)
        .filter(TweetAnalysis.analyzed_at >= since)
        .all()
    )


def get_events_updated_after(db: Session, since: datetime) -> list[Event]:
    """Active events whose `last_updated_at` is at or after `since` (UTC)."""
    return (
        db.query(Event)
        .filter(Event.last_updated_at >= since, Event.is_active == True)  # noqa: E712
        .all()
    )


# ---------------------------------------------------------------------------
# App settings (key/value preferences — e.g. UI lang)
# ---------------------------------------------------------------------------


def get_app_setting(db: Session, key: str, default: str | None = None) -> str | None:
    row = db.get(AppSetting, key)
    if row is None or row.value is None:
        return default
    return row.value


def set_app_setting(db: Session, key: str, value: str) -> AppSetting:
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=value)
        db.add(row)
    else:
        row.value = value
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------------------
# Service probes
# ---------------------------------------------------------------------------


def upsert_service_probe(
    db: Session,
    service: str,
    status: str,
    *,
    latency_ms: int | None = None,
    error: str | None = None,
) -> ServiceProbe:
    row = db.get(ServiceProbe, service)
    now = datetime.now(timezone.utc)
    if row is None:
        row = ServiceProbe(
            service=service,
            status=status,
            latency_ms=latency_ms,
            error=error,
            checked_at=now,
        )
        db.add(row)
    else:
        row.status = status
        row.latency_ms = latency_ms
        row.error = error
        row.checked_at = now
    db.commit()
    db.refresh(row)
    return row


def list_service_probes(db: Session) -> list[dict[str, Any]]:
    rows = db.query(ServiceProbe).order_by(ServiceProbe.service.asc()).all()
    return [
        {
            "service": r.service,
            "status": r.status,
            "latency_ms": r.latency_ms,
            "error": r.error,
            "checked_at": r.checked_at.isoformat() if r.checked_at else None,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Scan-run history (BY SCAN ROUND view) — infer sub-runs and tweet ownership
# from time windows + source patterns instead of a dedicated FK schema.
# ---------------------------------------------------------------------------


def _scan_run_window_end(run: ScanRun) -> datetime:
    """End boundary used to attribute child runs / tweets to a master run.

    Adds a 60s buffer past completed_at to absorb commit drift; falls back
    to now when the run is still in flight.
    """
    if run.completed_at is not None:
        return _as_db_naive_utc(run.completed_at) + timedelta(seconds=60)
    return _as_db_naive_utc(datetime.now(timezone.utc)) + timedelta(seconds=60)


def _serialize_scan_run(run: ScanRun) -> dict[str, Any]:
    error_message = run.error_message
    if (
        not error_message
        and run.status == "completed"
        and (run.tweets_found or 0) == 0
    ):
        if run.scan_type == "discover":
            error_message = (
                "No matching tweets returned in this scan window. "
                "The search request completed, but X/browser fallback produced an empty result after keyword filtering."
            )
        elif run.scan_type == "trending":
            error_message = (
                "No trending topics returned. X guide API completed but returned an empty trends module after fallback attempts."
            )
        elif run.scan_type == "timeline":
            error_message = (
                "No timeline tweets returned in this scan window. "
                "The request completed without a fatal parser error."
            )

    metadata: dict[str, Any] | None = None
    if run.metadata_json:
        try:
            metadata = json.loads(run.metadata_json)
        except (TypeError, json.JSONDecodeError):
            metadata = None

    return {
        "id": run.id,
        "scan_type": run.scan_type,
        "source_detail": run.source_detail,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "status": run.status,
        "tweets_found": run.tweets_found or 0,
        "error_message": error_message,
        "metadata": metadata,
    }


def _expected_scan_sub_runs(
    *, existing: list[dict[str, Any]], master_id: int
) -> list[dict[str, Any]]:
    """Synthetic rows for interrupted master scans that never reached a stage."""
    expected: list[tuple[str, str | None]] = [("trending", None)]
    legacy_topics = {"ai", "crypto", "finance", "invest"}
    expected.extend(
        ("discover", topic)
        for topic in settings.scan_topics
        if topic not in legacy_topics
    )
    if settings.scan_include_timeline:
        expected.append(("timeline", None))
    expected.extend(("list", list_id) for list_id in settings.scan_list_ids)

    seen = {
        (str(item.get("scan_type") or ""), item.get("source_detail"))
        for item in existing
    }
    missing: list[dict[str, Any]] = []
    for idx, (scan_type, source_detail) in enumerate(expected, start=1):
        if (scan_type, source_detail) in seen:
            continue
        missing.append(
            {
                "id": -(master_id * 100 + idx),
                "scan_type": scan_type,
                "source_detail": source_detail,
                "started_at": None,
                "completed_at": None,
                "status": "skipped",
                "tweets_found": 0,
                "error_message": (
                    "This stage was not reached before a newer scan cycle started."
                ),
                "metadata": None,
            }
        )
    return missing


def query_recent_full_scan_runs(
    db: Session, *, limit: int = 20
) -> list[dict[str, Any]]:
    """Recent master full-scan runs with their child sub-scans inferred by time window.

    For each row in scan_runs WHERE scan_type='full', collect the sub-runs
    whose started_at falls within [master.started_at, master.completed_at + 60s].
    Returns a list of dicts shaped like ScanRunFullInfo (see schemas.py).
    """
    masters = (
        db.query(ScanRun)
        .filter(ScanRun.scan_type == "full")
        .order_by(desc(ScanRun.started_at))
        .limit(limit)
        .all()
    )
    if not masters:
        return []

    earliest = min(
        _as_db_naive_utc(m.started_at)
        for m in masters
        if m.started_at is not None
    )
    latest_end = max(_scan_run_window_end(m) for m in masters)

    candidates = (
        db.query(ScanRun)
        .filter(
            ScanRun.scan_type != "full",
            ScanRun.started_at >= earliest,
            ScanRun.started_at <= latest_end,
        )
        .order_by(ScanRun.started_at.asc())
        .all()
    )

    master_starts = [
        _as_db_naive_utc(m.started_at) if m.started_at is not None else None
        for m in masters
    ]

    results: list[dict[str, Any]] = []
    for idx, master in enumerate(masters):
        if master.started_at is None:
            sub_runs: list[dict[str, Any]] = []
        else:
            master_started = _as_db_naive_utc(master.started_at)
            window_end = _scan_run_window_end(master)
            next_master_started = master_starts[idx - 1] if idx > 0 else None
            if next_master_started is not None:
                window_end = min(window_end, next_master_started)
            sub_runs = [
                _serialize_scan_run(c)
                for c in candidates
                if c.started_at is not None
                and master_started <= _as_db_naive_utc(c.started_at) < window_end
            ]
        interrupted = master.status == "running" and next_master_started is not None
        if interrupted:
            sub_runs.extend(
                _expected_scan_sub_runs(existing=sub_runs, master_id=master.id)
            )
        sub_tweets_found = sum(int(s.get("tweets_found") or 0) for s in sub_runs)
        results.append(
            {
                "id": master.id,
                "started_at": master.started_at.isoformat()
                if master.started_at
                else None,
                "completed_at": master.completed_at.isoformat()
                if master.completed_at
                else None,
                "status": "partial" if interrupted else master.status,
                "tweets_found": master.tweets_found or sub_tweets_found,
                "events_identified": master.events_identified or 0,
                "error_message": (
                    "Scan cycle was interrupted before completion because a newer "
                    "full scan started. Some configured sources were not reached."
                    if interrupted
                    else master.error_message
                ),
                "sub_runs": sub_runs,
            }
        )
    return results


def query_tweets_for_scan_run(
    db: Session, *, run_id: int, limit: int = 200
) -> tuple[list[dict[str, Any]], int]:
    """Return tweets attributable to a single sub-scan run.

    Inference rules based on scan_type and source_detail:
      - 'trending'  → no tweets stored (return empty)
      - 'discover'  → source LIKE 'search:{topic}%' OR 'browser-search:{topic}%' OR 'timeline-fallback:{topic}%'
      - 'timeline'  → source = 'timeline'
      - 'list'      → source = 'list:{list_id}'
      - 'full'      → return empty (the master run owns no tweets directly; query its sub-runs instead)

    Time window: first_seen_at BETWEEN started_at AND COALESCE(completed_at, NOW()) + 60s
    Joins latest TweetAnalysis (LEFT JOIN, latest by analyzed_at) per tweet.
    Returns (tweet_with_analysis_dict_list, total_count).
    Order by tweet.first_seen_at DESC, then tweet.id DESC.
    """
    run = db.get(ScanRun, run_id)
    if run is None or run.started_at is None:
        return [], 0

    scan_type = run.scan_type or ""
    if scan_type == "full":
        return [], 0

    latest_analysis = (
        db.query(
            TweetAnalysis.tweet_id,
            func.max(TweetAnalysis.id).label("max_id"),
        )
        .group_by(TweetAnalysis.tweet_id)
        .subquery()
    )

    snapshot_base = (
        db.query(Tweet, TweetAnalysis)
        .join(TweetMetricSnapshot, TweetMetricSnapshot.tweet_id == Tweet.id)
        .outerjoin(latest_analysis, Tweet.id == latest_analysis.c.tweet_id)
        .outerjoin(TweetAnalysis, TweetAnalysis.id == latest_analysis.c.max_id)
        .filter(TweetMetricSnapshot.scan_run_id == run_id)
    )

    snapshot_total = snapshot_base.count()
    if snapshot_total > 0:
        rows = (
            snapshot_base.order_by(
                TweetMetricSnapshot.id.asc(),
            )
            .limit(limit)
            .all()
        )
        return _serialize_tweet_analysis_rows(rows), snapshot_total

    detail = run.source_detail or ""
    source_filter = None
    if scan_type == "trending":
        source_filter = Tweet.source.like("trending:%")
    elif scan_type == "discover" and detail:
        source_filter = or_(
            Tweet.source == f"search:{detail}",
            Tweet.source == f"browser-search:{detail}",
            Tweet.source == f"timeline-fallback:{detail}",
            Tweet.source.like(f"search:{detail}%"),
            Tweet.source.like(f"browser-search:{detail}%"),
            Tweet.source.like(f"timeline-fallback:{detail}%"),
            # Browser fallback source labels may contain the expanded query
            # instead of the short topic name. The scan-run time window is
            # already narrow, so include search-like sources within it.
            Tweet.source.like("search:%"),
            Tweet.source.like("browser-search:%"),
            Tweet.source.like("timeline-fallback:%"),
        )
    elif scan_type == "timeline":
        source_filter = Tweet.source == "timeline"
    elif scan_type == "list" and detail:
        source_filter = Tweet.source == f"list:{detail}"
    else:
        return [], 0

    run_started = _as_db_naive_utc(run.started_at)
    window_end = _scan_run_window_end(run)

    base = (
        db.query(Tweet, TweetAnalysis)
        .outerjoin(latest_analysis, Tweet.id == latest_analysis.c.tweet_id)
        .outerjoin(TweetAnalysis, TweetAnalysis.id == latest_analysis.c.max_id)
        .filter(
            and_(
                source_filter,
                Tweet.first_seen_at >= run_started,
                Tweet.first_seen_at <= window_end,
            )
        )
    )

    total = base.count()
    rows = (
        base.order_by(desc(Tweet.first_seen_at), desc(Tweet.id))
        .limit(limit)
        .all()
    )

    return _serialize_tweet_analysis_rows(rows), total


def _serialize_tweet_analysis_rows(
    rows: list[tuple[Tweet, TweetAnalysis | None]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for tweet, analysis in rows:
        results.append(
            {
                "tweet": {
                    "id": tweet.id,
                    "author": tweet.author,
                    "author_name": tweet.author_name,
                    "text": tweet.text,
                    "text_zh": tweet.text_zh or "",
                    "created_at": tweet.created_at.isoformat()
                    if tweet.created_at
                    else None,
                    "likes": tweet.likes or 0,
                    "retweets": tweet.retweets or 0,
                    "replies": tweet.replies or 0,
                    "views": tweet.views or 0,
                    "quote_count": tweet.quote_count or 0,
                    "bookmark_count": tweet.bookmark_count or 0,
                    "url": tweet.url,
                    "source": tweet.source,
                    "is_retweet": bool(tweet.is_retweet),
                    "is_quote": bool(tweet.is_quote),
                },
                "analysis": {
                    "category": analysis.category if analysis else None,
                    "importance": analysis.importance if analysis else 0.0,
                    "info_value": analysis.info_value if analysis else 0.0,
                    "invest_value": analysis.invest_value if analysis else 0.0,
                    "summary": analysis.summary if analysis else None,
                    "summary_en": analysis.summary_en if analysis else None,
                    "reasoning": analysis.reasoning if analysis else None,
                    "reasoning_en": analysis.reasoning_en if analysis else None,
                    "analyzed_at": analysis.analyzed_at.isoformat()
                    if analysis and analysis.analyzed_at
                    else None,
                },
            }
        )
    return results


def query_trending_kols(
    db: Session,
    *,
    days: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Rank authors by appearances in Global Trending tweet snapshots."""
    filters = [TweetMetricSnapshot.source.like("trending:%")]
    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        filters.append(TweetMetricSnapshot.observed_at >= cutoff)

    trending_count_expr = func.count(TweetMetricSnapshot.id)
    scan_count_expr = func.count(func.distinct(TweetMetricSnapshot.scan_run_id))
    tweet_count_expr = func.count(func.distinct(Tweet.id))
    max_views_expr = func.max(TweetMetricSnapshot.views)

    base = (
        db.query(
            Tweet.author.label("screen_name"),
            func.max(Tweet.author_name).label("author_name"),
            trending_count_expr.label("trending_count"),
            scan_count_expr.label("scan_count"),
            tweet_count_expr.label("tweet_count"),
            max_views_expr.label("max_views"),
            func.max(TweetMetricSnapshot.observed_at).label("last_seen_at"),
        )
        .join(Tweet, Tweet.id == TweetMetricSnapshot.tweet_id)
        .filter(and_(*filters), Tweet.author != "")
        .group_by(Tweet.author)
    )

    total = base.count()
    rows = (
        base.order_by(
            desc(trending_count_expr),
            desc(scan_count_expr),
            desc(max_views_expr),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    results: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=offset + 1):
        results.append(
            {
                "id": idx,
                "screen_name": row.screen_name,
                "author_name": row.author_name,
                "trending_count": int(row.trending_count or 0),
                "scan_count": int(row.scan_count or 0),
                "tweet_count": int(row.tweet_count or 0),
                "max_views": int(row.max_views or 0),
                "last_seen_at": row.last_seen_at.isoformat()
                if row.last_seen_at
                else None,
            }
        )
    return results, total
