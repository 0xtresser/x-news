"""Lark (飞书) webhook integration — send news summaries to a group.

Uses the Custom Bot Webhook approach:
- Zero auth setup, just a webhook URL
- Supports rich 'post' messages with headers, bold, links
- No SDK needed, pure HTTP POST

Setup:
1. Open Lark group → Settings → Bots → Add Bot → Custom Bot
2. Copy the webhook URL
3. Set LARK_WEBHOOK_URL in .env
4. Optionally set LARK_WEBHOOK_SECRET for signature verification
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone, timedelta
from typing import Any

import httpx

from src.config import settings, log
from src.db import crud


def _gen_sign(secret: str, timestamp: int) -> str:
    """Generate HMAC-SHA256 signature for Lark webhook."""
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def _build_post_content(
    events: list[dict[str, Any]],
    tweets: list[dict[str, Any]],
    kols: list[dict[str, Any]],
    period_label: str,
    lang: str = "zh",
) -> dict:
    """Build a Lark 'post' message body for news summary."""
    is_en = lang == "en"
    content_blocks: list[list[dict]] = []

    # Header
    if is_en:
        header_text = f"Top news in last {period_label}\n"
    else:
        header_text = f"以下是过去{period_label}的热点速报\n"
    content_blocks.append(
        [
            {
                "tag": "text",
                "text": header_text,
                "style": ["bold"],
            },
        ]
    )

    # Events section
    if events:
        events_label = "\n🔥 Hot Events\n" if is_en else "\n🔥 热点事件\n"
        content_blocks.append(
            [
                {"tag": "text", "text": events_label, "style": ["bold"]},
            ]
        )
        for i, ev in enumerate(events[:8], 1):
            hotness = ev.get("effective_hotness", ev.get("hotness", 0))
            domain = ev.get("domain", "?")
            if is_en:
                name = ev.get("event_name_en") or ev.get("event_name", "?")
                summary = ev.get("summary_en") or ev.get("summary", "")
                action = ev.get("action_hint_en") or ev.get("action_hint", "")
                heat_label = "heat"
            else:
                name = ev.get("event_name", "?")
                summary = ev.get("summary", "")
                action = ev.get("action_hint", "")
                heat_label = "热度"
            line = f"{i}. [{domain}] {name} ({heat_label} {hotness})\n    {summary}"
            if action:
                line += f"\n    💡 {action}"
            content_blocks.append([{"tag": "text", "text": line + "\n"}])

    # Top tweets section
    if tweets:
        tweets_label = "\n📰 Top Tweets\n" if is_en else "\n📰 高价值推文 TOP 5\n"
        content_blocks.append(
            [
                {"tag": "text", "text": tweets_label, "style": ["bold"]},
            ]
        )
        for i, tw in enumerate(tweets[:5], 1):
            tweet_data = tw.get("tweet", {})
            analysis = tw.get("analysis", {})
            author = tweet_data.get("author", "?")
            importance = analysis.get("importance", 0)
            if is_en:
                summary = (
                    analysis.get("summary_en")
                    or analysis.get("summary")
                    or tweet_data.get("text", "")[:60]
                )
                imp_label = "importance"
                source_label = "view source"
            else:
                summary = analysis.get("summary", tweet_data.get("text", "")[:60])
                imp_label = "重要性"
                source_label = "查看原文"
            url = tweet_data.get("url", "")
            paragraph = [
                {"tag": "text", "text": f"{i}. @{author} ({imp_label} {importance}) "},
            ]
            if url:
                paragraph.append({"tag": "a", "text": source_label, "href": url})
            paragraph.append({"tag": "text", "text": f"\n    {summary}\n"})
            content_blocks.append(paragraph)

    # KOLs section
    if kols:
        kols_label = "\n👤 KOLs\n" if is_en else "\n👤 核心 KOL\n"
        content_blocks.append(
            [
                {"tag": "text", "text": kols_label, "style": ["bold"]},
            ]
        )
        for i, kol in enumerate(kols[:5], 1):
            sn = kol.get("screen_name", "?")
            score = kol.get("overall_score", 0)
            rec = {"worth_following": "✅", "maybe": "⚠️", "not_worth": "❌"}.get(
                kol.get("recommendation", ""), "?"
            )
            if is_en:
                reasoning = (kol.get("reasoning_en") or kol.get("reasoning") or "")[:80]
                score_label = "score"
            else:
                reasoning = (kol.get("reasoning") or "")[:80]
                score_label = "评分"
            line = f"{i}. @{sn} {rec} ({score_label} {score})\n    {reasoning}"
            content_blocks.append([{"tag": "text", "text": line + "\n"}])

    # Footer
    footer = "\n— Sent by X-News" if is_en else "\n— X-News 自动推送"
    content_blocks.append(
        [
            {"tag": "text", "text": footer},
        ]
    )

    if is_en:
        title = f"🔥 Top news · last {period_label} · {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC"
    else:
        title = f"🔥 {period_label}热点速报 · {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC"

    return {
        "post": {
            "zh_cn": {
                "title": title,
                "content": content_blocks,
            }
        }
    }


async def send_lark_message(content: dict, msg_type: str = "post") -> bool:
    """Send a message to the configured Lark webhook."""
    if not settings.lark_webhook_url:
        log.warning("[lark] No webhook URL configured")
        return False

    timestamp = int(time.time())
    payload: dict[str, Any] = {
        "msg_type": msg_type,
        "content": content,
    }

    if settings.lark_webhook_secret:
        payload["timestamp"] = str(timestamp)
        payload["sign"] = _gen_sign(settings.lark_webhook_secret, timestamp)

    try:
        async with httpx.AsyncClient() as http:
            resp = await http.post(
                settings.lark_webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=15.0,
            )
            resp.raise_for_status()
            result = resp.json()

            if result.get("code") != 0:
                log.error(f"[lark] API error: {result}")
                return False

            log.info("[lark] Message sent successfully")
            return True

    except Exception as e:
        log.error(f"[lark] Failed to send message: {e}")
        return False


async def send_12h_summary(db) -> bool:
    """Generate and send a 12-hour summary to Lark."""
    # Query top events from last 12h
    events, _ = crud.query_events(db, hours=12, limit=8)

    # Query top tweets from last 12h
    tweets, _ = crud.query_tweets_analyzed(db, hours=12, min_importance=5, limit=5)

    # Query top KOLs from last 12h
    kols, _ = crud.query_kols(db, hours=12, min_overall_score=5, limit=5)

    if not events and not tweets:
        log.info("[lark] No significant news in last 12h — skipping summary")
        return False

    lang = crud.get_app_setting(db, "lang") or "zh"
    period_label = "12 hours" if lang == "en" else "12小时"
    content = _build_post_content(events, tweets, kols, period_label, lang=lang)
    return await send_lark_message(content)
