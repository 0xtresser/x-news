"""APScheduler-based task scheduler with staggered execution.

Runs a full scan cycle every 30 minutes (configurable), with individual
tasks spread across the interval to avoid rate limiting.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from apscheduler.triggers.date import DateTrigger
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import desc

from src.config import settings, log
from src.db.engine import get_db
from src.db.models import ScanRun


_scheduler: AsyncIOScheduler | None = None
_twitter_client = None
_scan_cycle_running = False


def _round_up_to_next_ten_minutes(dt: datetime) -> datetime:
    dt = dt.astimezone(timezone.utc)
    minute_bucket = (
        (dt.minute // 10)
        + (0 if dt.minute % 10 == 0 and dt.second == 0 and dt.microsecond == 0 else 1)
    ) * 10
    rounded = dt.replace(second=0, microsecond=0)
    if minute_bucket >= 60:
        rounded = (rounded + timedelta(hours=1)).replace(minute=0)
    else:
        rounded = rounded.replace(minute=minute_bucket)
    return rounded


def _get_scan_schedule() -> tuple[bool, datetime]:
    db = get_db()
    try:
        latest_full_scan = (
            db.query(ScanRun)
            .filter(ScanRun.scan_type == "full")
            .order_by(desc(ScanRun.started_at))
            .first()
        )
    finally:
        db.close()

    last_started_at = latest_full_scan.started_at if latest_full_scan else None
    if last_started_at is None:
        now = datetime.now(timezone.utc)
        return True, _round_up_to_next_ten_minutes(
            now + timedelta(minutes=settings.scan_interval_minutes)
        )

    now = datetime.now(timezone.utc)
    earliest_next = last_started_at.astimezone(timezone.utc) + timedelta(
        minutes=settings.scan_interval_minutes
    )
    return False, _round_up_to_next_ten_minutes(max(now, earliest_next))


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(timezone="UTC")
    return _scheduler


def set_twitter_client(client) -> None:
    """Set the Twitter client for the scheduler to use."""
    global _twitter_client
    _twitter_client = client


async def _run_scan_cycle() -> None:
    """Execute a full scan cycle. Called by the scheduler."""
    from src.scanner import run_full_scan_cycle

    global _scan_cycle_running

    if _twitter_client is None:
        log.error("[scheduler] No Twitter client set — skipping scan cycle")
        return

    if _scan_cycle_running:
        log.warning(
            "[scheduler] Scan cycle already running — skipping overlapping trigger"
        )
        return

    log.info("[scheduler] Starting scan cycle...")
    _scan_cycle_running = True
    started_at = datetime.now(timezone.utc)

    # Calculate stagger: spread tasks across the interval
    # e.g. 30min interval, ~10 tasks → ~3min between tasks
    interval_seconds = settings.scan_interval_minutes * 60
    # Reserve last 20% of interval for AI analysis
    fetch_window = interval_seconds * 0.6
    estimated_tasks = 8  # trending + 4 topics + timeline + analysis + hotspot
    stagger = max(3.0, fetch_window / estimated_tasks)

    try:
        result = await run_full_scan_cycle(
            client=_twitter_client,
            topics=settings.scan_topics,
            list_ids=settings.scan_list_ids,
            include_timeline=settings.scan_include_timeline,
            stagger_seconds=stagger,
        )
        elapsed_seconds = (datetime.now(timezone.utc) - started_at).total_seconds()
        log.info(
            f"[scheduler] Scan cycle complete — "
            f"{result.get('analyses_count', 0)} analyses, "
            f"{result.get('events_count', 0)} events, "
            f"elapsed={elapsed_seconds:.1f}s"
        )
        if elapsed_seconds > settings.scan_interval_minutes * 60:
            log.warning(
                "[scheduler] Scan cycle exceeded the configured interval — "
                f"elapsed={elapsed_seconds:.1f}s interval={settings.scan_interval_minutes * 60:.1f}s"
            )

        # Bark push for above-threshold tweets / events analyzed in this cycle.
        # Failures are non-fatal — never let a push break the scan summary.
        if settings.bark_push_enabled:
            try:
                from src.bark_push import maybe_push_notifications

                await maybe_push_notifications(started_at)
            except Exception as e:
                log.warning(f"[scheduler] Bark push hook failed (non-fatal): {e}")
    except Exception as e:
        log.error(f"[scheduler] Scan cycle failed: {e}", exc_info=True)
    finally:
        _scan_cycle_running = False


async def _run_lark_summary() -> None:
    """Generate and send 12h summary to Lark. Called by the scheduler."""
    from src.lark import send_12h_summary

    if not settings.lark_webhook_url:
        return

    try:
        db = get_db()
        try:
            await send_12h_summary(db)
        finally:
            db.close()
    except Exception as e:
        log.error(f"[scheduler] Lark summary failed: {e}", exc_info=True)


async def _run_retention_cleanup() -> None:
    from src.db import crud

    try:
        db = get_db()
        try:
            removed = crud.cleanup_expired_data(db, settings.data_retention_days)
        finally:
            db.close()

        log.info(
            "[scheduler] Retention cleanup complete — "
            f"tweets={removed['tweets']}, analyses={removed['tweet_analyses']}, "
            f"events={removed['events']}, kols={removed['kols']}, scan_runs={removed['scan_runs']}"
        )
    except Exception as e:
        log.error(f"[scheduler] Retention cleanup failed: {e}", exc_info=True)


async def _run_tweet_draft_generation() -> None:
    """Generate Chinese tweet drafts from hot undrafted events.

    Picks up to 3 undrafted events per run from top 50 candidates.
    Dedup window is 6 hours to allow re-coverage of evolving events.
    """
    from src.db import crud
    from src.ai_analyzer import generate_tweet_draft
    from src.db.models import Event
    from sqlalchemy.orm import selectinload

    MAX_DRAFTS_PER_RUN = 3
    DEDUP_HOURS = 6
    CANDIDATE_POOL = 50

    try:
        db = get_db()
        try:
            # Find events that already have drafts (avoid duplicates)
            drafted_ids = crud.get_drafted_event_ids(db, hours=DEDUP_HOURS)

            # Query hot active events — large pool for more candidates
            candidates = (
                db.query(Event)
                .filter(Event.is_active == True)
                .options(selectinload(Event.tweets))
                .order_by(Event.effective_hotness.desc())
                .limit(CANDIDATE_POOL)
                .all()
            )

            # Collect undrafted events
            targets = [ev for ev in candidates if ev.id not in drafted_ids]

            if not targets:
                log.info("[scheduler] No undrafted hot events — skipping tweet draft")
                return

            drafted_count = 0
            for target_event in targets[:MAX_DRAFTS_PER_RUN]:
                # Format event data
                event_data = {
                    "event_name": target_event.event_name,
                    "domain": target_event.domain,
                    "effective_hotness": target_event.effective_hotness,
                    "invest_relevance": target_event.invest_relevance,
                    "summary": target_event.summary,
                    "action_hint": target_event.action_hint,
                }

                # Format related tweets
                tweet_dicts = []
                for t in (target_event.tweets or [])[:15]:
                    tweet_dicts.append({
                        "id": t.id,
                        "author": t.author,
                        "author_name": t.author_name,
                        "text": t.text,
                        "created_at": t.created_at.isoformat() if t.created_at else None,
                        "likes": t.likes,
                        "retweets": t.retweets,
                        "replies": t.replies,
                        "is_retweet": t.is_retweet,
                        "is_quote": t.is_quote,
                    })

                if not tweet_dicts:
                    log.info(f"[scheduler] Event '{target_event.event_name}' has no tweets — skipping")
                    continue

                # Generate draft
                try:
                    result = await generate_tweet_draft(event_data, tweet_dicts)
                except Exception as e:
                    log.error(f"[scheduler] Draft generation failed for '{target_event.event_name}': {e}")
                    continue

                if result is None:
                    log.warning(f"[scheduler] Draft generation returned None for '{target_event.event_name}'")
                    continue

                # Store draft
                source_tweets = [
                    f"@{t['author']}: {t['text'][:100]}" for t in tweet_dicts[:5]
                ]
                crud.store_tweet_draft(
                    db,
                    event_id=target_event.id,
                    event_name=target_event.event_name,
                    title=result.get("title", target_event.event_name),
                    content=result["content"],
                    source_summary=target_event.summary,
                    source_tweets=source_tweets,
                    llm_model=settings.llm_model,
                    title_en=result.get("title_en"),
                    content_en=result.get("content_en"),
                    source_summary_en=target_event.summary_en,
                )
                drafted_count += 1
                log.info(f"[scheduler] Tweet draft stored for event: {target_event.event_name}")

            log.info(f"[scheduler] Tweet draft run complete: {drafted_count} drafts generated")

        finally:
            db.close()
    except Exception as e:
        log.error(f"[scheduler] Tweet draft generation failed: {e}", exc_info=True)


def start_scheduler() -> AsyncIOScheduler:
    """Configure and start the scheduler with all jobs."""
    scheduler = get_scheduler()
    run_startup_scan, first_scan_time = _get_scan_schedule()

    if run_startup_scan:
        scheduler.add_job(
            _run_scan_cycle,
            trigger=DateTrigger(run_date=datetime.now(timezone.utc), timezone="UTC"),
            id="startup_scan",
            name="Startup Twitter scan",
            replace_existing=True,
            max_instances=1,
        )

    scheduler.add_job(
        _run_scan_cycle,
        trigger=IntervalTrigger(
            minutes=settings.scan_interval_minutes,
            start_date=first_scan_time,
            timezone="UTC",
        ),
        id="scan_cycle",
        name="Twitter scan cycle",
        replace_existing=True,
        max_instances=1,  # Don't overlap scans
        next_run_time=first_scan_time,
    )

    # Lark 12h summary
    if settings.lark_webhook_url:
        scheduler.add_job(
            _run_lark_summary,
            trigger=IntervalTrigger(hours=12),
            id="lark_summary",
            name="Lark 12h summary",
            replace_existing=True,
            max_instances=1,
        )

    scheduler.add_job(
        _run_retention_cleanup,
        trigger=IntervalTrigger(days=1),
        id="retention_cleanup",
        name="Retention cleanup",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        _run_tweet_draft_generation,
        trigger=IntervalTrigger(hours=1),
        id="tweet_draft_generation",
        name="Hourly tweet draft generation",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        _run_service_probes,
        trigger=IntervalTrigger(seconds=30),
        id="service_probes",
        name="Service health probes",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.start()
    if run_startup_scan:
        log.info(
            "[scheduler] No previous full scan found — startup scan will run immediately"
        )
    log.info(
        f"[scheduler] Next recurring scan scheduled for {first_scan_time.astimezone().isoformat()}"
    )
    log.info(
        f"[scheduler] Started — scan every {settings.scan_interval_minutes}min, "
        f"Lark every 12h {'(enabled)' if settings.lark_webhook_url else '(disabled)'}"
    )
    return scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("[scheduler] Stopped")
    _scheduler = None


def get_next_scan_time() -> datetime | None:
    scheduler = _scheduler
    if scheduler is None:
        return None

    next_times: list[datetime] = []
    for job_id in ("startup_scan", "scan_cycle"):
        job = scheduler.get_job(job_id)
        if job is not None and job.next_run_time is not None:
            next_times.append(job.next_run_time)

    if not next_times:
        return None

    return min(next_times)


def reschedule_scan_cycle() -> bool:
    """Reapply the current `settings.scan_interval_minutes` to the live scheduler.

    Called from `runtime_config.apply_runtime_updates` when an interval-affecting
    key is changed. Returns True if the job was rescheduled, False if the
    scheduler is not running yet (changes will take effect on next start).
    """
    if _scheduler is None or not _scheduler.running:
        return False

    job = _scheduler.get_job("scan_cycle")
    if job is None:
        return False

    new_trigger = IntervalTrigger(
        minutes=settings.scan_interval_minutes,
        timezone="UTC",
    )
    _scheduler.reschedule_job("scan_cycle", trigger=new_trigger)
    log.info(
        f"[scheduler] Rescheduled scan_cycle to every {settings.scan_interval_minutes}min"
    )
    return True


async def _run_service_probes() -> None:
    """Periodic health check for twikit / openai / bark / lark.

    Stores latest result per service in the `service_probes` table.
    Probes are best-effort — exceptions are recorded as `down` rows, never raised.
    """
    from src.db import crud

    db = get_db()
    try:
        await _probe_twikit(db)
        await _probe_openai(db)
        await _probe_bark(db)
        _probe_lark(db)
    except Exception as e:
        log.warning(f"[probes] probe job failed: {e}")
    finally:
        db.close()


async def _probe_twikit(db) -> None:
    from src.db import crud
    import time

    if _twitter_client is None:
        crud.upsert_service_probe(db, "twikit", "down", error="no client")
        return
    started = time.perf_counter()
    try:
        await _twitter_client.user()
        latency = int((time.perf_counter() - started) * 1000)
        crud.upsert_service_probe(db, "twikit", "ok", latency_ms=latency)
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        msg = str(exc)[:200]
        # Verification endpoint quirks aren't a real outage — surface as degraded.
        if "KEY_BYTE" in msg or "code\":34" in msg:
            crud.upsert_service_probe(db, "twikit", "degraded", latency_ms=latency, error=msg)
        else:
            crud.upsert_service_probe(db, "twikit", "down", latency_ms=latency, error=msg)


async def _probe_openai(db) -> None:
    from src.db import crud
    import time

    if not settings.llm_api_key or not settings.llm_base_url:
        crud.upsert_service_probe(db, "openai", "disabled", error="api_key/base_url not set")
        return
    started = time.perf_counter()
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
        await client.models.list()
        latency = int((time.perf_counter() - started) * 1000)
        crud.upsert_service_probe(db, "openai", "ok", latency_ms=latency)
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        crud.upsert_service_probe(db, "openai", "down", latency_ms=latency, error=str(exc)[:200])


async def _probe_bark(db) -> None:
    """Reachability check for the Bark server WITHOUT triggering a push.

    Earlier we hit `{server}/{key}/health` to "test", but that actually sends a
    push titled "health" to the user's phone every 30 seconds — exactly what
    we don't want. Probe just the server root instead, which never touches the
    device key.
    """
    from src.db import crud
    import time
    import httpx

    if not settings.bark_push_enabled or not settings.bark_key:
        crud.upsert_service_probe(db, "bark", "disabled", error="push not enabled / key empty")
        return
    started = time.perf_counter()
    server = (settings.bark_server or "https://api.day.app").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
            resp = await client.get(f"{server}/")
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code < 500:
            crud.upsert_service_probe(db, "bark", "ok", latency_ms=latency)
        else:
            crud.upsert_service_probe(
                db, "bark", "degraded", latency_ms=latency, error=f"HTTP {resp.status_code}"
            )
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        crud.upsert_service_probe(db, "bark", "down", latency_ms=latency, error=str(exc)[:200])


def _probe_lark(db) -> None:
    """Lark probe is just URL parse + DNS resolve; we never want to send a real
    message just to check liveness."""
    from src.db import crud
    import socket
    from urllib.parse import urlparse

    if not settings.lark_webhook_url:
        crud.upsert_service_probe(db, "lark", "disabled", error="webhook_url empty")
        return
    try:
        host = urlparse(settings.lark_webhook_url).hostname
        if not host:
            crud.upsert_service_probe(db, "lark", "down", error="invalid url")
            return
        socket.gethostbyname(host)
        crud.upsert_service_probe(db, "lark", "ok")
    except Exception as exc:
        crud.upsert_service_probe(db, "lark", "down", error=str(exc)[:200])


VALID_SCAN_TARGETS = ("trending", "timeline")  # plus discover:<topic>, list:<id>


def _parse_target(target: str | None) -> tuple[str, str | None] | None:
    """Validate a scan target identifier. Returns (kind, detail) or None for full."""
    if not target:
        return None
    t = target.strip()
    if t in VALID_SCAN_TARGETS:
        return (t, None)
    if t.startswith("discover:") and len(t) > len("discover:"):
        return ("discover", t.split(":", 1)[1])
    if t.startswith("list:") and len(t) > len("list:"):
        return ("list", t.split(":", 1)[1])
    raise ValueError(f"unknown scan target: {target}")


async def _run_targeted_sub_scan(kind: str, detail: str | None) -> None:
    """Run a single sub-scan (no AI / clustering / KOL / decay).

    Used by manual triggers for fast diagnostic re-runs of a single source.
    """
    from src.scanner import scan_discover, scan_list, scan_timeline, scan_trending

    if _twitter_client is None:
        log.error("[scheduler] No Twitter client — skipping targeted scan")
        return

    global _scan_cycle_running
    if _scan_cycle_running:
        log.warning("[scheduler] Scan cycle already running — skipping targeted scan")
        return

    _scan_cycle_running = True
    started_at = datetime.now(timezone.utc)
    try:
        if kind == "trending":
            await scan_trending(_twitter_client)
        elif kind == "timeline":
            await scan_timeline(_twitter_client)
        elif kind == "discover":
            await scan_discover(_twitter_client, detail or "")
        elif kind == "list":
            await scan_list(_twitter_client, detail or "")
        else:
            log.error(f"[scheduler] Unknown targeted kind: {kind}")
        elapsed = (datetime.now(timezone.utc) - started_at).total_seconds()
        log.info(f"[scheduler] Targeted scan {kind}:{detail or ''} done in {elapsed:.1f}s")
    finally:
        _scan_cycle_running = False


def trigger_manual_scan(target: str | None = None) -> dict:
    """Schedule a one-off scan cycle (or single-target sub-scan) to run immediately.

    `target` accepts: None (full cycle), "trending", "timeline",
    "discover:<topic>", "list:<id>".

    Returns a status dict:
      - {"status": "scheduled", "job_id": "..."}: queued
      - {"status": "invalid_target"}: target string failed validation
      - {"status": "already_running"}: a scan cycle is currently in progress
      - {"status": "no_client"}: scheduler has no Twitter client yet
      - {"status": "scheduler_off"}: scheduler is not running
    """
    if _scheduler is None or not _scheduler.running:
        return {"status": "scheduler_off"}
    if _twitter_client is None:
        return {"status": "no_client"}
    if _scan_cycle_running:
        return {"status": "already_running"}

    try:
        parsed = _parse_target(target)
    except ValueError as exc:
        return {"status": "invalid_target", "detail": str(exc)}

    now = datetime.now(timezone.utc)
    job_id = f"manual_scan_{int(now.timestamp())}"
    if parsed is None:
        callable_ = _run_scan_cycle
        name = "Manual Twitter scan (full)"
    else:
        kind, detail = parsed

        async def callable_():  # closure captures kind/detail
            await _run_targeted_sub_scan(kind, detail)

        name = f"Manual Twitter scan ({kind}{':' + detail if detail else ''})"

    _scheduler.add_job(
        callable_,
        trigger=DateTrigger(run_date=now, timezone="UTC"),
        id=job_id,
        name=name,
        replace_existing=True,
        max_instances=1,
    )
    log.info(f"[scheduler] {name} queued (job_id={job_id})")
    return {"status": "scheduled", "job_id": job_id, "target": target or "full"}
