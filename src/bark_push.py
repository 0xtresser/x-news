"""Bark iOS push notifications for hot events.

Two notification tiers:
  Level 1 (active):  popup notification with a silent sound file
  Level 2 (passive): silently added to the notification list

Threshold + dedup logic:
  * score >= resolved_bark_push_threshold_active -> level 1
  * score >= bark_push_threshold_passive  -> level 2
  * below                                 -> no push
The `push_history` table prevents same-level re-push for the same subject;
upgrading from passive to active inserts a separate row (different level).

Push failures are logged but never raised — a failed Bark call must not break
the scan cycle that triggered it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from src.config import log, settings
from src.db import crud
from src.db.engine import get_session_factory
from src.db.models import Event

LEVEL_ACTIVE = 1
LEVEL_PASSIVE = 2

LEVEL_PRESETS: dict[int, dict[str, str]] = {
    LEVEL_ACTIVE: {
        "level": "active",
        "sound": "silence",
    },
    LEVEL_PASSIVE: {
        "level": "passive",
        "sound": "silence",
    },
}

GROUP_ALL = "all"
GROUP_AI = "ai"
GROUP_CRYPTO = "crypto"

_AI_GROUP_KEYWORDS = (
    "ai",
    "人工智能",
    "llm",
    "gpt",
    "openai",
    "anthropic",
    "deepseek",
    "machine learning",
    "模型",
    "agent",
)
_CRYPTO_GROUP_KEYWORDS = (
    "crypto",
    "web3",
    "bitcoin",
    "btc",
    "ethereum",
    "eth",
    "defi",
    "nft",
    "blockchain",
    "链",
    "加密",
)

_PREVIEW_CHARS = 200
_MAX_EVENT_SOURCE_LINKS = 5


def resolve_level(score: float) -> int | None:
    """Map a 1-10 score to a Bark level (1 / 2) or None if below threshold."""
    if score >= settings.resolved_bark_push_threshold_active:
        return LEVEL_ACTIVE
    if score >= settings.bark_push_threshold_passive:
        return LEVEL_PASSIVE
    return None


def _truncate(text: str | None, n: int = _PREVIEW_CHARS) -> str:
    if not text:
        return ""
    if len(text) <= n:
        return text
    return text[:n].rstrip() + "…"


async def _post_bark(payload: dict[str, Any]) -> bool:
    """POST to Bark; return True on api code 200, False otherwise (logged)."""
    if not settings.bark_key:
        log.warning("bark: BARK_KEY not set, skipping push")
        return False
    endpoint = f"{settings.bark_server.rstrip('/')}/{settings.bark_key}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(endpoint, json=payload)
        if r.status_code == 200:
            try:
                if r.json().get("code") == 200:
                    return True
            except Exception:
                pass
        log.warning(
            f"bark: push failed status={r.status_code} body={r.text[:200]}"
        )
        return False
    except httpx.HTTPError as e:
        log.warning(f"bark: push error: {e}")
        return False


async def push(
    level: int,
    title: str,
    body: str,
    group: str,
    url: str | None = None,
    subtitle: str | None = None,
) -> bool:
    """Send a Bark notification at the given level.

    LEVEL_ACTIVE  -> popup notification with sound=silence.
    LEVEL_PASSIVE -> silent list entry with sound=silence.
    Returns True on successful delivery; False on any failure (logged, not raised).
    """
    if level not in LEVEL_PRESETS:
        log.warning(f"bark: unknown level {level}, skipping push")
        return False
    payload: dict[str, Any] = dict(LEVEL_PRESETS[level])
    payload["title"] = title
    payload["body"] = body
    payload["group"] = group
    if subtitle:
        payload["subtitle"] = subtitle
    if url:
        payload["url"] = url
    return await _post_bark(payload)


def _event_source_url(tweet: Any) -> str:
    url = getattr(tweet, "url", None)
    if url:
        return str(url)
    tweet_id = getattr(tweet, "id", "")
    author = getattr(tweet, "author", "")
    if tweet_id and author:
        return f"https://x.com/{author}/status/{tweet_id}"
    return ""


def _event_metrics(event: Event) -> dict[str, Any]:
    tweets = list(event.tweets or [])
    total_likes = sum(int(getattr(t, "likes", 0) or 0) for t in tweets)
    total_retweets = sum(int(getattr(t, "retweets", 0) or 0) for t in tweets)
    authors = sorted(
        {str(getattr(t, "author", "")) for t in tweets if getattr(t, "author", "")}
    )
    source_urls = [_event_source_url(t) for t in tweets]
    source_urls = [u for u in source_urls if u]
    return {
        "tweet_count": len(tweets),
        "total_likes": total_likes,
        "total_retweets": total_retweets,
        "authors": authors[:10],
        "source_urls": source_urls[:_MAX_EVENT_SOURCE_LINKS],
    }


def _build_event_push_payload(event: Event, lang: str = "zh") -> dict[str, str]:
    score = float(event.effective_hotness or 0)
    metrics = _event_metrics(event)
    is_en = lang == "en"

    if is_en:
        display_name = event.event_name_en or event.event_name or "Unnamed event"
        summary_text = event.summary_en or event.summary
        action_text = event.action_hint_en or event.action_hint
        title = f"Event • Heat {score:.1f} • {display_name}"
    else:
        display_name = event.event_name or "未命名事件"
        summary_text = event.summary
        action_text = event.action_hint
        title = f"事件 • 热度 {score:.1f} • {display_name}"

    body_parts: list[str] = []
    if summary_text:
        label = "Analysis" if is_en else "分析"
        body_parts.append(f"{label}：{_truncate(summary_text, 260)}")
    if action_text:
        label = "Action" if is_en else "建议"
        body_parts.append(f"{label}：{_truncate(action_text, 140)}")

    if is_en:
        body_parts.append(
            "Data："
            f"heat {score:.1f}"
            f" / base {float(event.base_hotness or 0):.1f}"
            f" / invest {float(event.invest_relevance or 0):.1f}"
            f" / tweets {metrics['tweet_count']}"
            f" / likes {metrics['total_likes']}"
            f" / retweets {metrics['total_retweets']}"
        )
    else:
        body_parts.append(
            "数据："
            f"热度 {score:.1f}"
            f" / 原始 {float(event.base_hotness or 0):.1f}"
            f" / 投资 {float(event.invest_relevance or 0):.1f}"
            f" / 推文 {metrics['tweet_count']} 条"
            f" / 点赞 {metrics['total_likes']}"
            f" / 转发 {metrics['total_retweets']}"
        )

    if metrics["authors"]:
        prefix = "KOLs：" if is_en else "KOL："
        body_parts.append(
            prefix + " ".join(f"@{author}" for author in metrics["authors"][:6])
        )
    if metrics["source_urls"]:
        links = "\n".join(
            f"#{idx + 1} {url}"
            for idx, url in enumerate(metrics["source_urls"])
        )
        prefix = "Sources：" if is_en else "来源："
        body_parts.append(f"{prefix}\n{links}")

    search_url = f"https://x.com/search?q={quote(event.event_name or '')}"
    return {
        "title": title,
        "body": "\n\n".join(body_parts),
        "url": search_url,
        "subtitle": event.domain or "",
    }


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    folded = text.lower()
    return any(keyword in folded for keyword in keywords)


def resolve_event_group(event: Event) -> str:
    """Map an event to one of the Bark groups: all / ai / crypto."""
    domain = (event.domain or "").strip().lower()
    if domain in {"crypto", "web3"}:
        return GROUP_CRYPTO
    if domain in {"ai", "artificial_intelligence"}:
        return GROUP_AI

    searchable = " ".join(
        part
        for part in (
            event.event_name,
            event.summary,
            event.action_hint,
            event.domain,
        )
        if part
    )
    if _contains_any(searchable, _CRYPTO_GROUP_KEYWORDS):
        return GROUP_CRYPTO
    if domain == "tech" or _contains_any(searchable, _AI_GROUP_KEYWORDS):
        return GROUP_AI
    return GROUP_ALL


_current_push_lang: str = "zh"


async def _push_event(event: Event, level: int) -> bool:
    payload = _build_event_push_payload(event, lang=_current_push_lang)
    return await push(
        level=level,
        title=payload["title"],
        body=payload["body"],
        group=resolve_event_group(event),
        url=payload["url"],
        subtitle=payload["subtitle"],
    )


async def maybe_push_notifications(since: datetime) -> dict[str, int]:
    """Push above-threshold events updated since `since`.

    No-op when bark_push_enabled is False or BARK_KEY is missing.
    Returns a counts dict: {"tweets_pushed": 0, "events_pushed": N, "skipped": N}.
    """
    counts = {"tweets_pushed": 0, "events_pushed": 0, "skipped": 0}
    if not settings.bark_push_enabled:
        return counts
    if not settings.bark_key:
        log.warning("bark: enabled but BARK_KEY missing — skipping all pushes")
        return counts

    Session = get_session_factory()
    db = Session()
    global _current_push_lang
    try:
        try:
            _current_push_lang = crud.get_app_setting(db, "lang") or "zh"
        except Exception:  # noqa: BLE001 — fallback when session impl lacks `.get`
            _current_push_lang = "zh"
        events = sorted(
            crud.get_events_updated_after(db, since),
            key=lambda e: float(e.effective_hotness or 0),
            reverse=True,
        )
        for event in events:
            score = float(event.effective_hotness or 0)
            level = resolve_level(score)
            if level is None:
                continue
            if crud.was_pushed_at_level(db, "event", str(event.id), level):
                counts["skipped"] += 1
                continue
            ok = await _push_event(event, level)
            if ok:
                crud.record_push(db, "event", str(event.id), level, score)
                counts["events_pushed"] += 1
    finally:
        db.close()

    if counts["tweets_pushed"] or counts["events_pushed"]:
        log.info(
            f"bark: pushed {counts['events_pushed']} event(s), "
            f"skipped={counts['skipped']}"
        )
    return counts
