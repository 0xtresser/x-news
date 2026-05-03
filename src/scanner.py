"""Scanner service — orchestrates fetch → analyze → store pipeline.

Wraps existing twitter.py and ai_analyzer.py functions to write results
into the database instead of (or in addition to) JSON files.
"""

from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from src.config import settings, log
from src.db.engine import get_db
from src.db import crud
from src.db.models import Tweet
from src.hotness import refresh_all_event_hotness


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _hours_ago(hours: float) -> datetime:
    return _now_utc() - timedelta(hours=hours)


def _format_exception(exc: Exception) -> str:
    message = str(exc)
    if message:
        return f"{type(exc).__name__}: {message}"
    return repr(exc)


def _db_id(value: object) -> int:
    return cast(int, value)


def _optional_db_id(value: object | None) -> int | None:
    return None if value is None else cast(int, value)


# ---------------------------------------------------------------------------
# Individual scan tasks
# ---------------------------------------------------------------------------


GLOBAL_TRENDING_TOPIC_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("crypto", "Cryptocurrency"),
    ("technology", "Technology"),
    ("news", "News"),
    ("ai", "AI"),
)


async def scan_trending(client: Any) -> dict[str, Any]:
    """Fetch Global Trending and real topic tabs from X's Global Trending page."""
    from src.twitter import (
        fetch_global_trending_category_tweets,
        fetch_global_trending_home_tweets,
    )

    db = get_db()
    run = crud.create_scan_run(db, "trending")
    try:
        collected: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        global_trending_url = "https://x.com/i/jf/global-trending/home"

        def _store_trending_step(
            label: str,
            tweets: list[dict[str, Any]],
            sub_run_id: int,
        ) -> tuple[int, list[dict[str, Any]]]:
            added = 0
            sub_tweets: list[dict[str, Any]] = []
            for tweet in tweets:
                tid = str(tweet.get("id", ""))
                if not tid or tid in seen_ids:
                    continue
                tweet["source"] = f"trending:{label}"
                tweet["source_detail"] = label
                collected.append(tweet)
                sub_tweets.append(tweet)
                seen_ids.add(tid)
                added += 1
            crud.upsert_tweets_batch(db, sub_tweets, scan_run_id=sub_run_id)
            return added, sub_tweets

        async def _collect_global(limit: int) -> int:
            label = "global"
            sub_run = crud.create_scan_run(db, "trending_topic", source_detail=label)
            log.info(
                f"[scanner] Trending step '{label}' started: limit={limit}, url={global_trending_url}"
            )
            try:
                tweets = await fetch_global_trending_home_tweets(limit=limit)
            except Exception as exc:
                error = _format_exception(exc)
                log.warning(
                    f"[scanner] Trending step '{label}' skipped after direct page error: {error}"
                )
                crud.complete_scan_run(
                    db,
                    sub_run,
                    error_message=error,
                    metadata={"label": label, "url": global_trending_url, "limit": limit},
                )
                return 0
            added, _ = _store_trending_step(label, tweets, _db_id(sub_run.id))
            crud.complete_scan_run(
                db,
                sub_run,
                tweets_found=added,
                metadata={
                    "label": label,
                    "url": global_trending_url,
                    "limit": limit,
                    "fetched": len(tweets),
                    "added": added,
                },
            )
            log.info(
                f"[scanner] Trending step '{label}' completed: fetched={len(tweets)}, added={added}, unique_total={len(collected)}"
            )
            return added

        async def _collect_topic(
            label: str,
            category_label: str,
            limit: int,
        ) -> int:
            sub_run = crud.create_scan_run(db, "trending_topic", source_detail=label)
            log.info(
                f"[scanner] Trending step '{label}' started: limit={limit}, category={category_label}, url={global_trending_url}"
            )
            try:
                tweets = await fetch_global_trending_category_tweets(
                    category_label=category_label,
                    source_detail=label,
                    limit=limit,
                )
            except Exception as exc:
                error = _format_exception(exc)
                log.warning(
                    f"[scanner] Trending step '{label}' skipped after direct category error: {error}"
                )
                crud.complete_scan_run(
                    db,
                    sub_run,
                    error_message=error,
                    metadata={
                        "label": label,
                        "category": category_label,
                        "url": global_trending_url,
                        "limit": limit,
                    },
                )
                return 0
            added, _ = _store_trending_step(label, tweets, _db_id(sub_run.id))
            crud.complete_scan_run(
                db,
                sub_run,
                tweets_found=added,
                metadata={
                    "label": label,
                    "category": category_label,
                    "url": global_trending_url,
                    "limit": limit,
                    "fetched": len(tweets),
                    "added": added,
                },
            )
            log.info(
                f"[scanner] Trending step '{label}' completed: fetched={len(tweets)}, added={added}, unique_total={len(collected)}"
            )
            return added

        await _collect_global(50)
        for label, category_label in GLOBAL_TRENDING_TOPIC_CATEGORIES:
            await _collect_topic(label, category_label, 20)
            await asyncio.sleep(settings.delay_browse * random.uniform(0.25, 0.75))

        log.info(
            f"[scanner] Trending: Global page plus {len(GLOBAL_TRENDING_TOPIC_CATEGORIES)} real topic categories, {len(collected)} unique tweets stored"
        )
        crud.complete_scan_run(
            db,
            run,
            tweets_found=0,
            metadata={
                "trends": [],
                "tweet_count": len(collected),
                "subtopics": [label for label, _ in GLOBAL_TRENDING_TOPIC_CATEGORIES],
                "mode": "global_trending_page_topics",
                "url": global_trending_url,
            },
        )
        return {
            "type": "trending",
            "count": len(collected),
            "data": [],
            "tweets": collected,
        }
    except Exception as e:
        error = _format_exception(e)
        log.error(f"[scanner] Trending scan failed: {error}", exc_info=True)
        crud.complete_scan_run(db, run, error_message=error)
        return {"type": "trending", "count": 0, "error": error}
    finally:
        db.close()


async def scan_discover(client: Any, topic: str) -> dict[str, Any]:
    """Search tweets for a topic and store them."""
    from src.twitter import search_tweets, TOPIC_QUERIES

    query = TOPIC_QUERIES.get(topic)
    if not query:
        return {
            "type": "discover",
            "topic": topic,
            "count": 0,
            "error": f"Unknown topic: {topic}",
        }

    db = get_db()
    run = crud.create_scan_run(db, "discover", source_detail=topic)
    try:
        since = _hours_ago(1)  # last 1 hour of tweets
        tweets = await search_tweets(
            client,
            topic,
            since=since,
            until=None,
            limit=50,
            sort="top",
            min_faves=5,
        )
        log.info(f"[scanner] Search '{topic}': {len(tweets)} tweets found")

        # Store tweets in DB
        crud.upsert_tweets_batch(db, tweets, scan_run_id=_db_id(run.id))
        crud.complete_scan_run(db, run, tweets_found=len(tweets))
        return {
            "type": "discover",
            "topic": topic,
            "count": len(tweets),
            "tweets": tweets,
        }
    except Exception as e:
        error = _format_exception(e)
        log.error(f"[scanner] Search '{topic}' failed: {error}", exc_info=True)
        crud.complete_scan_run(db, run, error_message=error)
        return {"type": "discover", "topic": topic, "count": 0, "error": error}
    finally:
        db.close()


async def scan_timeline(client: Any) -> dict[str, Any]:
    """Fetch home timeline and store tweets."""
    from src.twitter import fetch_timeline

    db = get_db()
    run = crud.create_scan_run(db, "timeline")
    try:
        since = _hours_ago(1)
        tweets = await fetch_timeline(client, since=since, until=None, limit=50)
        log.info(f"[scanner] Timeline: {len(tweets)} tweets found")

        crud.upsert_tweets_batch(db, tweets, scan_run_id=_db_id(run.id))
        crud.complete_scan_run(db, run, tweets_found=len(tweets))
        return {"type": "timeline", "count": len(tweets), "tweets": tweets}
    except Exception as e:
        error = _format_exception(e)
        log.error(f"[scanner] Timeline scan failed: {error}", exc_info=True)
        crud.complete_scan_run(db, run, error_message=error)
        return {"type": "timeline", "count": 0, "error": error}
    finally:
        db.close()


async def scan_list(client: Any, list_id: str) -> dict[str, Any]:
    """Fetch tweets from a Twitter list and store them."""
    from src.twitter import fetch_list_tweets

    db = get_db()
    run = crud.create_scan_run(db, "list", source_detail=list_id)
    try:
        since = _hours_ago(1)
        tweets = await fetch_list_tweets(
            client, list_id, since=since, until=None, limit=50
        )
        log.info(f"[scanner] List '{list_id}': {len(tweets)} tweets found")

        crud.upsert_tweets_batch(db, tweets, scan_run_id=_db_id(run.id))
        crud.complete_scan_run(db, run, tweets_found=len(tweets))
        return {
            "type": "list",
            "list_id": list_id,
            "count": len(tweets),
            "tweets": tweets,
        }
    except Exception as e:
        error = _format_exception(e)
        log.error(f"[scanner] List '{list_id}' scan failed: {error}", exc_info=True)
        crud.complete_scan_run(db, run, error_message=error)
        return {"type": "list", "list_id": list_id, "count": 0, "error": error}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AI analysis tasks (run after fetching)
# ---------------------------------------------------------------------------


async def analyze_new_tweets(
    tweets: list[dict[str, Any]], scan_run_id: int | None = None
) -> list[dict[str, Any]]:
    """Analyze a batch of tweets with AI and store results in DB."""
    from src.ai_analyzer import (
        ANALYSIS_SYSTEM_PROMPT,
        ANALYSIS_USER_PROMPT,
        _format_tweet_for_analysis,
        _repair_truncated_json,
        apply_low_credibility_guard,
    )
    import re
    from openai import AsyncOpenAI

    if not settings.llm_api_key or not tweets:
        return []

    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    tweets_by_id: dict[str, dict[str, Any]] = {
        str(t.get("id", "")): t for t in tweets
    }

    def _parse_analyses_response(response_text: str) -> list[dict[str, Any]]:
        response_text = re.sub(r"<think>[\s\S]*?</think>", "", response_text).strip()

        if response_text.startswith("```"):
            response_text = response_text.split("\n", 1)[1]
            response_text = response_text.rsplit("```", 1)[0].strip()

        try:
            parsed = json.loads(response_text)
        except json.JSONDecodeError:
            repaired = _repair_truncated_json(response_text)
            if not repaired:
                raise
            parsed = json.loads(repaired)

        if not isinstance(parsed, list):
            raise ValueError("AI analysis response is not a JSON array")
        return parsed

    def _chunk_label(chunk: list[dict[str, Any]]) -> str:
        ids = [str(t.get("id", "?")) for t in chunk[:3]]
        suffix = "..." if len(chunk) > 3 else ""
        return f"size={len(chunk)} ids={','.join(ids)}{suffix}"

    def _split_chunk(
        chunk: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        midpoint = max(1, len(chunk) // 2)
        return chunk[:midpoint], chunk[midpoint:]

    async def _request_chunk(chunk: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tweets_block = "\n".join(_format_tweet_for_analysis(t) for t in chunk)
        response = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": ANALYSIS_USER_PROMPT.format(tweets_block=tweets_block),
                },
            ],
            max_tokens=4096,
            temperature=0.3,
        )
        content = response.choices[0].message.content if response.choices else None
        if not content:
            return []
        return _parse_analyses_response(content.strip())

    async def _analyze_chunk_with_recovery(
        chunk: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        try:
            return await _request_chunk(chunk)
        except Exception as e:
            log.error(
                f"[scanner] AI analysis failed for chunk {_chunk_label(chunk)}: {e}"
            )
            if len(chunk) <= 1:
                return []

            left, right = _split_chunk(chunk)
            log.warning(
                f"[scanner] Retrying AI analysis by splitting chunk {_chunk_label(chunk)} into {len(left)} + {len(right)}"
            )
            recovered: list[dict[str, Any]] = []
            recovered.extend(await _analyze_chunk_with_recovery(left))
            if right:
                recovered.extend(await _analyze_chunk_with_recovery(right))
            return recovered

    all_results: list[dict[str, Any]] = []
    batch_size = 10

    for i in range(0, len(tweets), batch_size):
        chunk = tweets[i : i + batch_size]
        all_results.extend(await _analyze_chunk_with_recovery(chunk))

    all_results = apply_low_credibility_guard(all_results, tweets_by_id)

    # Store in DB
    if all_results:
        db = get_db()
        try:
            crud.store_tweet_analyses_batch(db, all_results, scan_run_id)
            log.info(f"[scanner] Stored {len(all_results)} analyses in DB")
        finally:
            db.close()

    # Backfill text_zh for tweets that LLM didn't translate
    missing_zh: list[dict[str, Any]] = []
    for a in all_results:
        tid = str(a.get("tweet_id", ""))
        if not a.get("text_zh") and tid in tweets_by_id:
            missing_zh.append(tweets_by_id[tid])

    if missing_zh:
        from src.ai_analyzer import translate_texts

        texts = [str(t.get("text", "")) for t in missing_zh]
        try:
            translations = await translate_texts(texts, item_label="推文正文")
            db = get_db()
            try:
                for i, t in enumerate(missing_zh):
                    tid = str(t.get("id", ""))
                    zh = translations[i] if i < len(translations) else ""
                    if zh and zh.strip():
                        tweet = db.get(Tweet, tid)
                        if tweet is not None and not getattr(tweet, "text_zh", None):
                            setattr(tweet, "text_zh", zh.strip())
                db.commit()
                log.info(f"[scanner] Backfilled text_zh for {len(missing_zh)} tweets")
            finally:
                db.close()
        except Exception as exc:
            log.warning(f"[scanner] text_zh backfill failed: {exc}")

    return all_results


async def run_hotspot_analysis(
    tweets: list[dict[str, Any]], scan_run_id: int | None = None
) -> list[dict[str, Any]]:
    """Run hotspot event clustering and store results in DB."""
    from src.ai_analyzer import aggregate_hotspots

    events = await aggregate_hotspots(tweets)

    if events:
        db = get_db()
        try:
            stored = crud.store_events_batch(db, events, scan_run_id)
            log.info(f"[scanner] Stored {len(stored)} events in DB")
        finally:
            db.close()

    return events


async def run_kol_discovery(
    events: list[dict[str, Any]],
    tweets: list[dict[str, Any]],
    client: Any,
    scan_run_id: int | None = None,
    max_kols: int = 5,
) -> list[dict[str, Any]]:
    """Discover and evaluate top KOLs behind hotspot events.

    For each event, identify the most active authors and evaluate them.
    """
    from src.ai_analyzer import evaluate_kol
    from src.twitter import fetch_user_tweets, _resolve_user
    from collections import Counter

    if not events or not tweets:
        return []

    tweets_by_id = {str(t["id"]): t for t in tweets}
    all_evaluations: list[dict[str, Any]] = []

    for event in events[:3]:  # Top 3 events only to limit API calls
        tweet_ids = event.get("tweet_ids", [])
        if not tweet_ids:
            continue

        # Count authors in this event's tweets
        author_counts: Counter[str] = Counter()
        for tid in tweet_ids:
            tweet = tweets_by_id.get(str(tid))
            if tweet:
                author_counts[tweet.get("author", "")] += 1

        # Evaluate top authors
        top_authors = [a for a, _ in author_counts.most_common(max_kols) if a]

        for author in top_authors:
            try:
                user_tweets = await fetch_user_tweets(client, author, count=20)
                if not user_tweets:
                    continue

                user_obj = await _resolve_user(client, author)
                followers = 0
                bio = ""
                if user_obj:
                    followers = getattr(user_obj, "followers_count", 0) or 0
                    bio = getattr(user_obj, "description", "") or ""

                evaluation = await evaluate_kol(
                    user_tweets,
                    author,
                    followers_count=followers,
                    bio=bio,
                )
                if evaluation:
                    # Store in DB
                    db = get_db()
                    try:
                        # Find the DB event ID
                        from src.db.models import Event as EventModel

                        db_event = (
                            db.query(EventModel)
                            .filter(EventModel.event_name == event.get("event_name"))
                            .first()
                        )
                        event_db_id = _optional_db_id(db_event.id if db_event else None)
                        evaluation["tweet_count"] = len(user_tweets)
                        crud.store_kol_evaluation(
                            db, evaluation, event_db_id, scan_run_id
                        )
                        all_evaluations.append(evaluation)
                    finally:
                        db.close()

                # Rate limit between KOL evaluations
                await asyncio.sleep(settings.delay_browse * random.uniform(0.5, 1.5))

            except Exception as e:
                log.error(f"[scanner] KOL evaluation for @{author} failed: {e}")

    return all_evaluations


# ---------------------------------------------------------------------------
# Full scan cycle — orchestrates everything
# ---------------------------------------------------------------------------


async def run_full_scan_cycle(
    client: Any,
    topics: list[str] | None = None,
    list_ids: list[str] | None = None,
    include_timeline: bool = True,
    stagger_seconds: float = 3.0,
) -> dict[str, Any]:
    """Run a complete scan cycle with staggered task execution.

    Tasks are spread across time to avoid rate limiting:
    1. trending
    2. search (per topic, staggered)
    3. timeline
    4. list tweets (per list, staggered)
    5. AI analysis of all new tweets
    6. hotspot aggregation
    7. KOL discovery for top events
    8. hotness decay recalculation
    """
    if topics is None:
        topics = ["ai", "crypto", "finance", "invest"]

    all_tweets: list[dict[str, Any]] = []
    results: dict[str, Any] = {"started_at": _now_utc().isoformat(), "tasks": []}

    # Create a master scan run
    db = get_db()
    master_run = crud.create_scan_run(db, "full")
    master_run_id = _db_id(master_run.id)
    db.close()

    # 1. Trending
    log.info("[scanner] === Step 1/8: Trending ===")
    trending_result = await scan_trending(client)
    all_tweets.extend(trending_result.get("tweets", []))
    results["tasks"].append(trending_result)
    await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))

    legacy_topics = {"ai", "crypto", "finance", "invest"}
    active_topics = [topic for topic in topics if topic not in legacy_topics]
    skipped_topics = [topic for topic in topics if topic in legacy_topics]
    if skipped_topics:
        log.info(
            f"[scanner] Skipping legacy discover searches covered by trending: {', '.join(skipped_topics)}"
        )

    # 2. Search (custom topics only; legacy ai/crypto/finance/invest are covered by trending)
    for i, topic in enumerate(active_topics):
        log.info(
            f"[scanner] === Step 2/8: Search '{topic}' ({i + 1}/{len(active_topics)}) ==="
        )
        discover_result = await scan_discover(client, topic)
        all_tweets.extend(discover_result.get("tweets", []))
        results["tasks"].append(discover_result)
        await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))

    # 3. Timeline
    if include_timeline:
        log.info("[scanner] === Step 3/8: Timeline ===")
        timeline_result = await scan_timeline(client)
        all_tweets.extend(timeline_result.get("tweets", []))
        results["tasks"].append(timeline_result)
        await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))

    # 4. List tweets
    if list_ids:
        for i, lid in enumerate(list_ids):
            log.info(
                f"[scanner] === Step 4/8: List '{lid}' ({i + 1}/{len(list_ids)}) ==="
            )
            list_result = await scan_list(client, lid)
            all_tweets.extend(list_result.get("tweets", []))
            results["tasks"].append(list_result)
            await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))

    # Deduplicate
    seen_ids: set[str] = set()
    unique_tweets: list[dict[str, Any]] = []
    for t in all_tweets:
        tid = str(t.get("id", ""))
        if tid and tid not in seen_ids:
            seen_ids.add(tid)
            unique_tweets.append(t)

    log.info(f"[scanner] Total unique tweets: {len(unique_tweets)}")

    # 5. AI tweet analysis
    if unique_tweets:
        log.info(
            f"[scanner] === Step 5/8: AI Analysis ({len(unique_tweets)} tweets) ==="
        )
        analyses = await analyze_new_tweets(unique_tweets, master_run_id)
        results["analyses_count"] = len(analyses)
        await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))
    else:
        results["analyses_count"] = 0

    # 6. Hotspot aggregation
    if unique_tweets:
        log.info("[scanner] === Step 6/8: Hotspot Aggregation ===")
        events = await run_hotspot_analysis(unique_tweets, master_run_id)
        results["events_count"] = len(events)
        await asyncio.sleep(stagger_seconds * random.uniform(0.5, 1.5))
    else:
        events = []
        results["events_count"] = 0

    # 7. KOL discovery
    if events and unique_tweets:
        log.info("[scanner] === Step 7/8: KOL Discovery ===")
        kol_evals = await run_kol_discovery(
            events, unique_tweets, client, master_run_id
        )
        results["kols_evaluated"] = len(kol_evals)
    else:
        results["kols_evaluated"] = 0

    # 8. Hotness decay recalculation
    log.info("[scanner] === Step 8/8: Hotness Decay ===")
    db = get_db()
    try:
        updated = refresh_all_event_hotness(db)
        results["events_decayed"] = updated
    finally:
        db.close()

    # Complete master run
    db = get_db()
    try:
        crud.complete_scan_run(
            db,
            master_run,
            tweets_found=len(unique_tweets),
            events_identified=len(events),
        )
    finally:
        db.close()

    results["completed_at"] = _now_utc().isoformat()
    log.info(
        f"[scanner] Full scan cycle complete: {len(unique_tweets)} tweets, {len(events)} events"
    )
    return results
