"""Twikit helpers for tweet fetching, relationship actions, and JSON export."""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from types import MethodType
from typing import Any, Awaitable, Callable, Literal, Sequence, TypeVar, cast
from urllib.parse import quote_plus, urlparse

from twikit import Client
from twikit.errors import NotFound, TooManyRequests, UserNotFound, UserUnavailable

import httpx
from src.config import log, settings


_TwitterResultT = TypeVar("_TwitterResultT")
_twitter_request_lock = asyncio.Lock()
_last_twitter_request_at = 0.0


def _jitter(base: float) -> float:
    return base * random.uniform(0.5, 1.5)


_QUERY_STOPWORDS = {
    "or",
    "and",
    "is",
    "retweet",
    "reply",
    "min_faves",
    "since",
    "until",
    "top",
    "latest",
}


def _transaction_headers(client: Client) -> dict[str, str]:
    language = client.language
    return {
        "Accept-Language": f"{language},{language.split('-')[0]};q=0.9",
        "Cache-Control": "no-cache",
        "Referer": "https://x.com",
        "User-Agent": client._user_agent,
    }


def _is_transaction_disabled(client: Client) -> bool:
    return bool(
        getattr(client.client_transaction, "_xnews_transaction_disabled", False)
    )


async def _refresh_search_transaction(client: Client) -> bool:
    transaction = client.client_transaction
    setattr(transaction, "home_page_response", None)
    setattr(transaction, "_xnews_transaction_disabled", False)
    try:
        await transaction.init(client.http, _transaction_headers(client))
    except Exception as exc:
        log.warning(f"Failed to refresh Twitter search transaction: {exc}")
        setattr(transaction, "_xnews_transaction_disabled", True)
        return False

    if _is_transaction_disabled(client):
        return False

    try:
        probe = transaction.generate_transaction_id(
            "GET", "/i/api/graphql/test/SearchTimeline"
        )
    except Exception as exc:
        log.warning(f"Twitter search transaction probe failed: {exc}")
        setattr(transaction, "_xnews_transaction_disabled", True)
        return False

    if not probe:
        log.warning("Twitter search transaction probe produced an empty transaction id")
        setattr(transaction, "_xnews_transaction_disabled", True)
        return False

    log.info(f"Refreshed Twitter search transaction id (length={len(probe)})")
    return True


# ── HyperLiquid ecosystem relevance scoring ──────────────────────────────

HL_ECOSYSTEM_KEYWORDS: list[str] = [
    "hyperliquid",
    "$hype",
    "hype/acc",
    "hyperliquid.xyz",
    "app.hyperliquid",
    "@hyperliquidx",
    "hip-1",
    "hip-2",
    "hip-3",
    "hip-4",
    "hip-5",
    "hlp vault",
    "hlp",
    "hyperev",
    "hyperevm",
    "hypurr",
    "hypurr fun",
    "hypurrfun",
    "hyperswap",
    "hypercroc",
    "hyperlend",
    "hyperlaunch",
    "kittenswap",
    "looped finance",
    "felix protocol",
    "thunderhead",
    "rage trade",
    "laminar markets",
    "keiko finance",
    "jeff yan",
    "chameleon_jeff",
    "purr/usdc",
    "$purr",
    "hyper foundation",
]

_HL_SINGLE_WORD_KEYWORDS: list[str] = [
    "hype",
    "perp dex",
]


def is_hl_related(text: str) -> bool:
    t = text.lower()
    if any(kw in t for kw in HL_ECOSYSTEM_KEYWORDS):
        return True
    for term in _HL_SINGLE_WORD_KEYWORDS:
        if re.search(rf"\b{re.escape(term)}\b", t):
            return True
    return False


def score_hl_relevance(tweets: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(tweets)
    if total == 0:
        return {"hl_tweets": 0, "total_tweets": 0, "ratio": 0.0, "matched_indices": []}
    matched: list[int] = []
    for i, t in enumerate(tweets):
        text = str(t.get("text", ""))
        if is_hl_related(text):
            matched.append(i)
    return {
        "hl_tweets": len(matched),
        "total_tweets": total,
        "ratio": round(len(matched) / total, 3),
        "matched_indices": matched,
    }


def _extract_search_keywords(topic: str, keyword_block: str) -> list[str]:
    if topic == "all":
        return []

    quoted = [m.group(1).lower() for m in re.finditer(r'"([^"]+)"', keyword_block)]
    bare = [
        token.lower()
        for token in re.findall(r"\$?[A-Za-z][A-Za-z0-9_+-]*", keyword_block)
        if token.lower() not in _QUERY_STOPWORDS and len(token) >= 2
    ]

    keywords: list[str] = []
    seen: set[str] = set()
    for token in [*quoted, *bare]:
        normalized = token.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        keywords.append(normalized)
    return keywords


def _keyword_match_score(text: str, keywords: Sequence[str]) -> int:
    if not keywords:
        return 1

    haystack = text.lower()
    score = 0
    for keyword in keywords:
        if " " in keyword:
            if keyword in haystack:
                score += 4
            continue

        if keyword.startswith("$"):
            if re.search(
                rf"(?<![A-Za-z0-9_]){re.escape(keyword.lower())}(?![A-Za-z0-9_])",
                haystack,
            ):
                score += 4
            continue

        if re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(keyword.lower())}(?![A-Za-z0-9_])", haystack
        ):
            score += 3 if len(keyword) >= 4 else 2

    return score


def _filter_search_results(
    tweets: Sequence[dict[str, Any]],
    *,
    topic: str,
    keyword_block: str,
    limit: int,
    min_faves: int,
) -> list[dict[str, Any]]:
    """Keep only search results whose text still matches the topic keywords."""
    keywords = _extract_search_keywords(topic, keyword_block)
    scored: list[tuple[int, int, int, int, dict[str, Any]]] = []
    seen_ids: set[str] = set()
    for tweet in tweets:
        tweet_id = str(tweet.get("id", ""))
        if not tweet_id or tweet_id in seen_ids:
            continue
        if min_faves > 0 and _coerce_count(tweet.get("likes", 0)) < min_faves:
            continue
        match_score = _keyword_match_score(str(tweet.get("text", "")), keywords)
        if match_score <= 0:
            continue
        scored.append(
            (
                match_score,
                _coerce_count(tweet.get("likes", 0)),
                _coerce_count(tweet.get("retweets", 0)),
                _coerce_count(tweet.get("views", 0)),
                tweet,
            )
        )
        seen_ids.add(tweet_id)

    scored.sort(key=lambda item: item[:4], reverse=True)
    filtered = [item[4] for item in scored[:limit]]
    if len(filtered) < len(tweets):
        log.info(
            f"Search post-filter for '{topic}' kept {len(filtered)}/{len(tweets)} tweets using {len(keywords)} keyword(s)"
        )
    return filtered


_JP_LOCAL_CONTEXT_RE = re.compile(
    r"(日本|東京|大阪|京都|沖縄|北海道|日テレ|フジテレビ|"
    r"Japan|Japanese|Tokyo|Osaka|Kyoto|Okinawa|Hokkaido)",
    re.IGNORECASE,
)
_JP_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def _is_probably_japan_local_trend(trend: dict[str, Any]) -> bool:
    """Heuristic guard against X returning Japan-local trends for worldwide."""
    name = str(trend.get("name") or "")
    domain = str(trend.get("domain") or "")
    grouped = " ".join(str(item) for item in trend.get("grouped_trends") or [])
    text = f"{name} {domain} {grouped}"
    if _JP_LOCAL_CONTEXT_RE.search(text):
        return True
    if _JP_KANA_RE.search(name):
        return True
    # A name mostly made of Japanese/CJK script is usually local noise in this
    # app's "worldwide" trend feed. Keep mixed/global terms like "$TOKEN" or
    # English hashtag text.
    if name:
        script_chars = len(_CJK_RE.findall(name))
        alnum_chars = len(re.findall(r"[A-Za-z0-9$#]", name))
        if script_chars >= 2 and script_chars > alnum_chars:
            return True
    return False


def _prefer_global_trends(trends: list[dict[str, Any]], *, min_keep: int) -> list[dict[str, Any]]:
    """Remove obvious Japan-local trends when the feed is heavily localized."""
    if not trends:
        return trends

    local_flags = [_is_probably_japan_local_trend(t) for t in trends]
    local_count = sum(local_flags)
    local_ratio = local_count / len(trends)
    if local_ratio < 0.35 and local_count < 5:
        return trends

    filtered = [trend for trend, is_local in zip(trends, local_flags) if not is_local]
    if len(filtered) < min_keep:
        log.warning(
            f"Worldwide trends looked Japan-local ({local_count}/{len(trends)}); "
            f"kept only {len(filtered)} broader trend(s), not falling back to local raw trends."
        )
        for i, trend in enumerate(filtered, 1):
            trend["rank"] = i
        return filtered

    log.warning(
        f"Worldwide trends looked Japan-local ({local_count}/{len(trends)}); "
        f"kept {len(filtered)} broader trend(s)."
    )
    for i, trend in enumerate(filtered, 1):
        trend["rank"] = i
    return filtered


async def _fallback_search_from_timeline(
    client: Client,
    *,
    topic: str,
    keyword_block: str,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    min_faves: int,
) -> list[dict[str, Any]]:
    fallback_limit = max(limit * 5, 100)
    log.warning(
        f"Falling back to timeline-based search for topic '{topic}' (limit={fallback_limit}) because SearchTimeline is unavailable"
    )

    keywords = _extract_search_keywords(topic, keyword_block)
    timeline_tweets = await fetch_timeline(
        client, since=since, until=until, limit=fallback_limit
    )

    filtered: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    scored: list[tuple[int, dict[str, Any]]] = []
    for tweet in timeline_tweets:
        tweet_id = str(tweet.get("id", ""))
        if not tweet_id or tweet_id in seen_ids:
            continue
        if min_faves > 0 and _coerce_count(tweet.get("likes", 0)) < min_faves:
            continue
        text = str(tweet.get("text", ""))
        match_score = _keyword_match_score(text, keywords)
        if match_score <= 0:
            continue
        scored.append(
            (
                match_score,
                {**tweet, "source": f"timeline-fallback:{topic}"},
            )
        )
        seen_ids.add(tweet_id)

    scored.sort(
        key=lambda item: (
            item[0],
            _coerce_count(item[1].get("likes", 0)),
            _coerce_count(item[1].get("retweets", 0)),
            _coerce_count(item[1].get("views", 0)),
        ),
        reverse=True,
    )
    filtered = [tweet for _, tweet in scored[:limit]]

    log.info(
        f"Timeline fallback search for '{topic}' matched {len(filtered)} tweets using {len(keywords)} keyword(s)"
    )
    return filtered


def _parse_metric_text(text: str) -> int:
    match = re.search(r"\d+(?:\.\d+)?\s*[KMBkmb]?", text.strip().replace(",", ""))
    text = (match.group(0) if match else "").strip().upper().replace(" ", "")
    if not text:
        return 0
    multipliers = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
    for suffix, mult in multipliers.items():
        if text.endswith(suffix):
            try:
                return int(float(text[: -len(suffix)].strip()) * mult)
            except (ValueError, TypeError):
                return 0
    try:
        return int(text)
    except (ValueError, TypeError):
        return 0


async def _extract_dom_metric(article: Any, testid: str) -> int:
    metric = article.locator(f'[data-testid="{testid}"]').first
    if not await metric.count():
        return 0
    try:
        aria = await metric.get_attribute("aria-label")
        if aria:
            nums = re.findall(r"[\d,]+(?:\.\d+)?[KMB]?", aria, re.IGNORECASE)
            if nums:
                return _parse_metric_text(nums[0])
        raw = (await metric.inner_text()).strip()
        if raw:
            return _parse_metric_text(raw)
    except Exception:
        pass
    return 0


async def _extract_group_metric(article: Any, label: str) -> int:
    group = article.locator('div[role="group"][aria-label]').first
    if not await group.count():
        return 0
    try:
        aria = await group.get_attribute("aria-label")
    except Exception:
        return 0
    if not aria:
        return 0
    match = re.search(
        rf"([\d,]+(?:\.\d+)?\s*[KMB]?)\s+{re.escape(label)}\b",
        aria,
        re.IGNORECASE,
    )
    return _parse_metric_text(match.group(1)) if match else 0


def _load_browser_cookies() -> list[dict[str, Any]]:
    cookie_path = settings.cookie_full_path
    raw_cookies = json.loads(cookie_path.read_text(encoding="utf-8"))

    browser_cookies: list[dict[str, Any]] = []
    if isinstance(raw_cookies, dict):
        for name, value in raw_cookies.items():
            if not name or value is None:
                continue
            browser_cookies.append(
                {
                    "name": str(name),
                    "value": str(value),
                    "domain": ".x.com",
                    "path": "/",
                    "httpOnly": name == "auth_token",
                    "secure": True,
                }
            )
    elif isinstance(raw_cookies, list):
        for item in raw_cookies:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if not name or value is None:
                continue
            browser_cookies.append(
                {
                    "name": str(name),
                    "value": str(value),
                    "domain": str(item.get("domain") or ".x.com"),
                    "path": str(item.get("path") or "/"),
                    "httpOnly": bool(item.get("httpOnly", name == "auth_token")),
                    "secure": bool(item.get("secure", True)),
                }
            )
    return browser_cookies


async def _tweet_from_browser_article(
    article: Any,
    *,
    source: str,
) -> dict[str, Any] | None:
    text_nodes = article.locator("div[lang]")
    text_parts = []
    for text_idx in range(await text_nodes.count()):
        part = (await text_nodes.nth(text_idx).inner_text()).strip()
        if part:
            text_parts.append(part)
    text = "\n".join(text_parts).strip()
    if not text:
        return None

    status_link = article.locator('a[href*="/status/"]').first
    href = await status_link.get_attribute("href") if await status_link.count() else None
    if not href:
        return None

    match = re.search(r"/([^/]+)/status/(\d+)", href)
    if not match:
        return None

    author = match.group(1)
    tweet_id = match.group(2)

    timestamp = article.locator("time").first
    created_at = None
    if await timestamp.count():
        created_at = await timestamp.get_attribute("datetime")

    likes = await _extract_dom_metric(article, "like")
    retweets = await _extract_dom_metric(article, "retweet")
    reply_count = await _extract_dom_metric(article, "reply")
    views = await _extract_group_metric(article, "views")

    display_name = author
    user_name_el = article.locator('div[data-testid="User-Name"]').first
    if await user_name_el.count():
        try:
            raw_name = await user_name_el.inner_text()
            parts = raw_name.split("\n")
            if parts:
                display_name = parts[0].strip() or author
        except Exception:
            pass

    return {
        "id": tweet_id,
        "source": source,
        "author": author,
        "author_id": "",
        "author_name": display_name,
        "text": text,
        "text_zh": text,
        "created_at": created_at,
        "likes": likes,
        "retweets": retweets,
        "replies": reply_count,
        "views": views,
        "quote_count": 0,
        "bookmark_count": 0,
        "is_retweet": False,
        "is_quote": False,
        "url": f"https://x.com/{author}/status/{tweet_id}",
    }


async def fetch_global_trending_home_tweets(limit: int = 50) -> list[dict[str, Any]]:
    """Fetch tweets directly from X's Global Trending home page.

    This intentionally does not fall back to search or home timeline: callers expect
    the returned tweets to match https://x.com/i/jf/global-trending/home.
    """
    if limit <= 0:
        return []
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        log.warning(f"Global Trending browser fetch unavailable: {exc}")
        return []

    url = "https://x.com/i/jf/global-trending/home"
    log.info(f"Fetching Global Trending page directly: {url}")

    try:
        browser_cookies = _load_browser_cookies()
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                viewport={"width": 1440, "height": 1080},
                locale="en-US",
            )
            try:
                await context.add_cookies(cast(Any, browser_cookies))
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                try:
                    await page.wait_for_selector(
                        'article[data-testid="tweet"]',
                        timeout=20_000,
                    )
                except Exception:
                    log.warning("Global Trending page did not render tweet articles")
                    return []

                for _ in range(8):
                    articles = page.locator('article[data-testid="tweet"]')
                    if await articles.count() >= limit:
                        break
                    await page.mouse.wheel(0, 2400)
                    await page.wait_for_timeout(1500)

                articles = page.locator('article[data-testid="tweet"]')
                count = min(await articles.count(), max(limit * 2, limit))
                tweets: list[dict[str, Any]] = []
                seen_ids: set[str] = set()
                for idx in range(count):
                    tweet = await _tweet_from_browser_article(
                        articles.nth(idx),
                        source="trending:global",
                    )
                    if not tweet:
                        continue
                    tweet_id = str(tweet.get("id") or "")
                    if not tweet_id or tweet_id in seen_ids:
                        continue
                    tweets.append(tweet)
                    seen_ids.add(tweet_id)
                    if len(tweets) >= limit:
                        break

                log.info(f"Global Trending page captured {len(tweets)} tweets")
                return tweets
            finally:
                await context.close()
                await browser.close()
    except Exception as exc:
        log.warning(f"Global Trending browser fetch failed: {exc}")
        return []


async def fetch_global_trending_category_tweets(
    *,
    category_label: str,
    source_detail: str,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Fetch tweets from a real category tab inside X's Global Trending page."""
    if limit <= 0:
        return []
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        log.warning(f"Global Trending category browser fetch unavailable: {exc}")
        return []

    url = "https://x.com/i/jf/global-trending/home"
    log.info(
        f"Fetching Global Trending category directly: {category_label} ({url})"
    )

    try:
        browser_cookies = _load_browser_cookies()
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                viewport={"width": 1440, "height": 1080},
                locale="en-US",
            )
            try:
                await context.add_cookies(cast(Any, browser_cookies))
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                try:
                    await page.wait_for_selector(
                        'article[data-testid="tweet"]',
                        timeout=20_000,
                    )
                    await page.get_by_text(category_label, exact=True).first.click(
                        timeout=10_000
                    )
                except Exception as exc:
                    log.warning(
                        f"Global Trending category '{category_label}' did not render: {exc}"
                    )
                    return []

                await page.wait_for_timeout(3500)
                for _ in range(6):
                    articles = page.locator('article[data-testid="tweet"]')
                    if await articles.count() >= limit:
                        break
                    await page.mouse.wheel(0, 2400)
                    await page.wait_for_timeout(1500)

                articles = page.locator('article[data-testid="tweet"]')
                count = min(await articles.count(), max(limit * 2, limit))
                tweets: list[dict[str, Any]] = []
                seen_ids: set[str] = set()
                for idx in range(count):
                    tweet = await _tweet_from_browser_article(
                        articles.nth(idx),
                        source=f"trending:{source_detail}",
                    )
                    if not tweet:
                        continue
                    tweet_id = str(tweet.get("id") or "")
                    if not tweet_id or tweet_id in seen_ids:
                        continue
                    tweets.append(tweet)
                    seen_ids.add(tweet_id)
                    if len(tweets) >= limit:
                        break

                log.info(
                    f"Global Trending category '{category_label}' captured {len(tweets)} tweets"
                )
                return tweets
            finally:
                await context.close()
                await browser.close()
    except Exception as exc:
        log.warning(f"Global Trending category '{category_label}' fetch failed: {exc}")
        return []


async def _fallback_search_in_browser(
    *,
    topic: str,
    query: str,
    keyword_block: str,
    limit: int,
) -> list[dict[str, Any]]:
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        log.warning(f"Browser search fallback unavailable: {exc}")
        return []

    search_url = f"https://x.com/search?q={quote_plus(query)}&src=typed_query&f=live"
    log.warning(f"Trying browser-based search fallback for topic '{topic}'")
    keywords = _extract_search_keywords(topic, keyword_block)

    try:
        browser_cookies = _load_browser_cookies()

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                viewport={"width": 1440, "height": 1080},
                locale="en-US",
            )
            try:
                await context.add_cookies(cast(Any, browser_cookies))
                page = await context.new_page()
                await page.goto(
                    search_url, wait_until="domcontentloaded", timeout=45_000
                )
                await page.wait_for_timeout(4000)

                for _ in range(3):
                    articles = page.locator('article[data-testid="tweet"]')
                    if await articles.count() >= limit:
                        break
                    await page.mouse.wheel(0, 2400)
                    await page.wait_for_timeout(1500)

                articles = page.locator('article[data-testid="tweet"]')
                count = min(await articles.count(), max(limit * 2, limit))
                scored: list[tuple[int, dict[str, Any]]] = []
                seen_ids: set[str] = set()

                for idx in range(count):
                    article = articles.nth(idx)
                    tweet = await _tweet_from_browser_article(
                        article,
                        source=f"browser-search:{topic}",
                    )
                    if not tweet:
                        continue
                    text = str(tweet.get("text") or "")
                    match_score = _keyword_match_score(text, keywords)
                    if match_score <= 0:
                        continue
                    tweet_id = str(tweet.get("id") or "")
                    if tweet_id in seen_ids:
                        continue

                    scored.append(
                        (
                            match_score,
                            tweet,
                        )
                    )
                    seen_ids.add(tweet_id)
                    if len(scored) >= max(limit * 2, limit):
                        break

                scored.sort(key=lambda item: item[0], reverse=True)
                tweets = [tweet for _, tweet in scored[:limit]]

                log.info(
                    f"Browser search fallback for '{topic}' captured {len(tweets)} tweets"
                )
                return tweets
            finally:
                await context.close()
                await browser.close()
    except Exception as exc:
        log.warning(f"Browser search fallback failed for '{topic}': {exc}")
        return []


def _ensure_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _datetime_to_iso(value: datetime | None) -> str | None:
    """Convert a datetime to a UTC ISO 8601 string."""
    if value is None:
        return None
    return _ensure_utc(value).isoformat()


def _coerce_count(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


async def _paced_twitter_call(
    func: Callable[[], Awaitable[_TwitterResultT]],
    *,
    delay: float,
    context: str,
) -> _TwitterResultT:
    global _last_twitter_request_at

    async with _twitter_request_lock:
        wait = _jitter(delay) - (time.monotonic() - _last_twitter_request_at)
        if wait > 0:
            log.info(f"Twitter pacing: waiting {wait:.1f}s before {context}")
            await asyncio.sleep(wait)

        try:
            return await func()
        finally:
            _last_twitter_request_at = time.monotonic()


def _request_delay(method: str, url: str) -> float:
    if method.upper() == "GET":
        return settings.delay_browse
    return 0.0


def install_request_pacing(client: Client) -> Client:
    if getattr(client, "_xnews_request_pacing_installed", False):
        return client

    original_request = client.request

    async def paced_request(
        self: Client,
        method: str,
        url: str,
        auto_unlock: bool = True,
        raise_exception: bool = True,
        **kwargs: Any,
    ) -> tuple[dict[str, Any] | Any, Any]:
        delay = _request_delay(method, url)
        if delay <= 0:
            return await original_request(
                method,
                url,
                auto_unlock=auto_unlock,
                raise_exception=raise_exception,
                **kwargs,
            )

        path = urlparse(url).path
        return await _paced_twitter_call(
            lambda: original_request(
                method,
                url,
                auto_unlock=auto_unlock,
                raise_exception=raise_exception,
                **kwargs,
            ),
            delay=delay,
            context=f"{method.upper()} {path}",
        )

    client.request = MethodType(paced_request, client)
    setattr(client, "_xnews_request_pacing_installed", True)
    log.info(
        f"Installed Twitter request pacing: GET requests wait {settings.delay_browse:.1f}s"
    )
    return client


def _tweet_created_at(tweet: Any) -> datetime | None:
    """Get a tweet's UTC creation datetime, or None if unavailable."""
    created_at = getattr(tweet, "created_at_datetime", None)
    if not isinstance(created_at, datetime):
        log.warning(
            f"Tweet {getattr(tweet, 'id', 'unknown')} is missing created_at_datetime — skipping"
        )
        return None
    return _ensure_utc(created_at)


def tweet_to_dict(tweet: Any, source: str) -> dict[str, Any]:
    """Convert a Twikit tweet object into a serialisable dictionary."""
    user = getattr(tweet, "user", None)
    author = getattr(user, "screen_name", "") or ""
    author_id = getattr(user, "id", "") or ""
    tweet_id = str(getattr(tweet, "id", "") or "")
    text = getattr(tweet, "full_text", None) or getattr(tweet, "text", "") or ""
    created_at = _tweet_created_at(tweet)
    default_url = (
        f"https://x.com/{author}/status/{tweet_id}" if author and tweet_id else ""
    )

    return {
        "id": tweet_id,
        "source": source,
        "author": author,
        "author_id": str(author_id),
        "author_name": getattr(user, "name", "") or "",
        "text": text,
        "created_at": created_at.isoformat() if created_at else None,
        "likes": _coerce_count(getattr(tweet, "favorite_count", 0)),
        "retweets": _coerce_count(getattr(tweet, "retweet_count", 0)),
        "replies": _coerce_count(getattr(tweet, "reply_count", 0)),
        "views": _coerce_count(getattr(tweet, "view_count", 0)),
        "quote_count": _coerce_count(getattr(tweet, "quote_count", 0)),
        "bookmark_count": _coerce_count(getattr(tweet, "bookmark_count", 0)),
        "is_retweet": bool(getattr(tweet, "retweeted_tweet", None)),
        "is_quote": bool(
            getattr(tweet, "quote", None) or getattr(tweet, "is_quote_status", False)
        ),
        "url": getattr(tweet, "url", None) or default_url,
    }


async def fetch_list_tweets(
    client: Client,
    list_id: str,
    since: datetime | None,
    until: datetime | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Fetch tweets from a Twitter list with UTC time filtering and pagination."""
    if limit <= 0:
        return []

    since_utc = _ensure_utc(since) if since is not None else None
    until_utc = _ensure_utc(until) if until is not None else None
    tweets: list[dict[str, Any]] = []
    page = 1
    cursor: str | None = None
    result = await client.get_list_tweets(list_id, count=100, cursor=cursor)

    while True:
        log.info(
            f"Fetching list {list_id} page {page} "
            f"(cursor={cursor or 'initial'}, collected={len(tweets)}/{limit})"
        )

        stop_pagination = False
        for tweet in result:
            created_at = _tweet_created_at(tweet)
            if created_at is None:
                continue
            if getattr(tweet, "retweeted_tweet", None) or getattr(tweet, "in_reply_to", None):
                continue

            if until_utc is not None and created_at > until_utc:
                continue

            if since_utc is not None and created_at < since_utc:
                stop_pagination = True
                break

            tweets.append(tweet_to_dict(tweet, source=f"list:{list_id}"))
            if len(tweets) >= limit:
                return tweets[:limit]

        if stop_pagination or not getattr(result, "next_cursor", None):
            break

        cursor = str(result.next_cursor)
        page += 1
        result = await result.next()

    return tweets


async def fetch_timeline(
    client: Client,
    since: datetime | None,
    until: datetime | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Fetch the latest timeline with UTC time filtering and pagination."""
    if limit <= 0:
        return []

    since_utc = _ensure_utc(since) if since is not None else None
    until_utc = _ensure_utc(until) if until is not None else None
    tweets: list[dict[str, Any]] = []
    page = 1
    cursor: str | None = None
    try:
        result = await client.get_latest_timeline(count=100, cursor=cursor)
    except KeyError as exc:
        raise RuntimeError(
            f"Latest timeline parser hit missing field {exc!r}"
        ) from exc

    while True:
        log.info(
            f"Fetching latest timeline page {page} "
            f"(cursor={cursor or 'initial'}, collected={len(tweets)}/{limit})"
        )

        stop_pagination = False
        for tweet in result:
            created_at = _tweet_created_at(tweet)
            if created_at is None:
                continue

            if until_utc is not None and created_at > until_utc:
                continue

            if since_utc is not None and created_at < since_utc:
                stop_pagination = True
                break

            tweets.append(tweet_to_dict(tweet, source="timeline"))
            if len(tweets) >= limit:
                return tweets[:limit]

        if stop_pagination or not getattr(result, "next_cursor", None):
            break

        cursor = str(result.next_cursor)
        page += 1
        try:
            result = await result.next()
        except KeyError as exc:
            if not tweets:
                raise RuntimeError(
                    f"Latest timeline pagination parser hit missing field {exc!r}"
                ) from exc
            log.warning(
                f"Latest timeline pagination parser hit missing field {exc!r}; "
                f"returning {len(tweets)} collected timeline tweets"
            )
            return tweets[:limit]

    return tweets


# ---------------------------------------------------------------------------
# Topic keyword presets for search command
# ---------------------------------------------------------------------------

TOPIC_QUERIES: dict[str, str] = {
    "ai": (
        '(AI OR "artificial intelligence" OR LLM OR GPT OR "machine learning"'
        ' OR OpenAI OR Anthropic OR deepseek OR "deep learning")'
    ),
    "crypto": (
        "(crypto OR cryptocurrency OR bitcoin OR ethereum OR web3"
        " OR DeFi OR NFT OR blockchain OR $BTC OR $ETH)"
    ),
    "finance": (
        '(stocks OR "stock market" OR "interest rate" OR Fed OR "central bank"'
        ' OR earnings OR IPO OR "S&P 500" OR NASDAQ OR "Wall Street"'
        " OR bonds OR treasury OR forex OR $SPY OR $QQQ)"
    ),
    "invest": (
        '(investing OR portfolio OR "venture capital" OR fundraising OR valuation'
        ' OR "bull market" OR "bear market" OR rally OR correction'
        " OR dividend OR hedge OR alpha OR $TSLA OR $NVDA)"
    ),
}


async def search_tweets(
    client: Client,
    topic: str,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    sort: str = "top",
    min_faves: int = 10,
    query_name: str | None = None,
    allow_timeline_fallback: bool = True,
) -> list[dict[str, Any]]:
    """Search Twitter for topic-related tweets with date filtering, filtering, and pagination.

    Parameters
    ----------
    topic : one of 'ai', 'crypto', 'finance', 'invest', 'all' (all combined),
            or a custom query string if not matching any preset
    since, until : optional UTC date boundaries
    limit : max tweets to collect
    sort : 'top' (engagement-ranked) or 'latest' (chronological)
    min_faves : minimum likes to filter noise (default 10, 0 to disable)
    """
    if limit <= 0:
        return []

    # Build query from topic preset(s) or custom query
    if topic == "all":
        parts = list(TOPIC_QUERIES.values())
        keyword_block = " OR ".join(parts)
    else:
        keyword_block = TOPIC_QUERIES.get(topic, topic)

    query_parts = [keyword_block, "-is:retweet -is:reply"]
    if min_faves > 0:
        query_parts.append(f"min_faves:{min_faves}")

    if since is not None:
        query_parts.append(f"since:{_ensure_utc(since).strftime('%Y-%m-%d')}")
    if until is not None:
        query_parts.append(f"until:{_ensure_utc(until).strftime('%Y-%m-%d')}")

    query = " ".join(query_parts)
    display_topic = query_name or topic
    log.info(f"{display_topic} query: {query}")
    fallback_note = (
        "before timeline fallback"
        if allow_timeline_fallback
        else "with timeline fallback disabled"
    )

    async def _fallback_after_browser() -> list[dict[str, Any]]:
        if not allow_timeline_fallback:
            log.warning(
                f"Timeline fallback disabled for '{display_topic}'; returning 0 tweets."
            )
            return []
        return await _fallback_search_from_timeline(
            client,
            topic=display_topic,
            keyword_block=keyword_block,
            since=since,
            until=until,
            limit=limit,
            min_faves=min_faves,
        )

    if _is_transaction_disabled(client):
        log.warning(
            "Twitter search transaction is disabled before SearchTimeline request. Trying one explicit refresh before falling back."
        )
        if not await _refresh_search_transaction(client):
            log.error(
                "Twitter search is unavailable because X client transaction generation is disabled. "
                f"Trying browser search fallback {fallback_note}."
            )
            browser_tweets = await _fallback_search_in_browser(
                topic=display_topic,
                query=query,
                keyword_block=keyword_block,
                limit=limit,
            )
            if browser_tweets:
                return browser_tweets
            return await _fallback_after_browser()

    raw_tweets: list[dict[str, Any]] = []
    page = 1

    # Map sort preference to Twitter product param.
    # "Top" = engagement-ranked, "Latest" = chronological.
    primary: Literal["Top", "Latest"] = "Top" if sort == "top" else "Latest"
    fallback: Literal["Top", "Latest"] = "Latest" if sort == "top" else "Top"

    products: tuple[Literal["Top", "Latest"], Literal["Top", "Latest"]] = (
        primary,
        fallback,
    )
    result = None
    for product in products:
        for attempt in range(2):
            try:
                result = await client.search_tweet(query, product, count=20)
                break
            except NotFound:
                if attempt == 0:
                    log.warning(
                        f"search_tweet returned 404 with product='{product}'. Refreshing transaction id and retrying once..."
                    )
                    if await _refresh_search_transaction(client):
                        continue
                    log.warning(
                        f"Could not refresh a valid Twitter search transaction id; trying browser search fallback {fallback_note}."
                    )
                    browser_tweets = await _fallback_search_in_browser(
                        topic=display_topic,
                        query=query,
                        keyword_block=keyword_block,
                        limit=limit,
                    )
                    if browser_tweets:
                        return browser_tweets
                    return await _fallback_after_browser()

                if product == primary:
                    log.warning(
                        f"search_tweet returned 404 with product='{primary}', "
                        f"retrying with product='{fallback}'..."
                    )
                    break

                log.error(
                    "Twitter search returned 404 for both Top and Latest. This usually means the SearchTimeline endpoint/query id has drifted, "
                    "or this account currently lacks search access for that endpoint. Login/cookies may still be valid because non-search endpoints can keep working."
                )
                browser_tweets = await _fallback_search_in_browser(
                    topic=display_topic,
                    query=query,
                    keyword_block=keyword_block,
                    limit=limit,
                )
                if browser_tweets:
                    return browser_tweets
                return await _fallback_after_browser()

        if result is not None:
            break

    if result is None:
        browser_tweets = await _fallback_search_in_browser(
            topic=display_topic,
            query=query,
            keyword_block=keyword_block,
            limit=limit,
        )
        if browser_tweets:
            return browser_tweets
        return await _fallback_after_browser()

    while True:
        log.info(f"Search page {page} (raw collected={len(raw_tweets)}/{limit})")

        for tweet in result:
            raw_tweets.append(tweet_to_dict(tweet, source=f"search:{display_topic}"))
            if len(raw_tweets) >= max(limit * 5, limit):
                return _filter_search_results(
                    raw_tweets,
                    topic=display_topic,
                    keyword_block=keyword_block,
                    limit=limit,
                    min_faves=min_faves,
                )

        if not getattr(result, "next_cursor", None):
            break

        page += 1
        try:
            result = await result.next()
        except NotFound:
            log.warning("Search pagination returned 404, stopping early.")
            break

    return _filter_search_results(
        raw_tweets,
        topic=display_topic,
        keyword_block=keyword_block,
        limit=limit,
        min_faves=min_faves,
    )


async def fetch_user_tweets(
    client: Client,
    screen_name: str,
    count: int = 20,
) -> list[dict[str, Any]]:
    """Fetch a user's recent tweets by screen name.

    Parameters
    ----------
    screen_name : Twitter handle (without @)
    count : number of recent tweets to fetch (default 20)
    """
    user = await _resolve_user(client, screen_name)
    if user is None:
        log.error(f"Cannot fetch tweets: @{screen_name} not found")
        return []

    tweets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    result = await client.get_user_tweets(user.id, "Tweets", count=min(count, 40))
    page = 1
    max_pages = 3
    consecutive_empty = 0

    while True:
        log.info(
            f"Fetching @{screen_name} tweets page {page} "
            f"(collected={len(tweets)}/{count})"
        )

        prev_count = len(tweets)
        for tweet in result:
            tid = str(getattr(tweet, "id", ""))
            if tid in seen_ids:
                continue
            seen_ids.add(tid)
            tweets.append(tweet_to_dict(tweet, source=f"user:{screen_name}"))
            if len(tweets) >= count:
                return tweets[:count]

        if len(tweets) == prev_count:
            consecutive_empty += 1
            if consecutive_empty >= 2:
                log.info(
                    f"No new tweets for {consecutive_empty} consecutive pages, stopping"
                )
                break
        else:
            consecutive_empty = 0

        if not getattr(result, "next_cursor", None):
            break

        if page >= max_pages:
            log.info(
                f"Reached max page limit ({max_pages}), returning {len(tweets)} tweets"
            )
            break

        page += 1
        result = await result.next()

    return tweets


async def fetch_user_following(
    client: Client,
    screen_name: str,
    count: int = 200,
) -> list[dict[str, Any]]:
    """Fetch the list of users a given account is following.

    Parameters
    ----------
    screen_name : Twitter handle (without @)
    count : max users to fetch (default 200)
    """
    user = await _resolve_user(client, screen_name)
    if user is None:
        log.error(f"Cannot fetch followings: @{screen_name} not found")
        return []

    users: list[dict[str, Any]] = []
    result = await client.get_user_following(user.id, count=min(count, 20))
    page = 1
    max_pages = max(count // 5, 20)

    while True:
        log.info(
            f"Fetching @{screen_name} followings page {page} "
            f"(collected={len(users)}/{count})"
        )

        prev_count = len(users)
        for u in result:
            users.append(
                {
                    "screen_name": getattr(u, "screen_name", ""),
                    "name": getattr(u, "name", ""),
                    "id": getattr(u, "id", ""),
                    "followers_count": _coerce_count(getattr(u, "followers_count", 0)),
                    "following_count": _coerce_count(getattr(u, "following_count", 0)),
                    "description": getattr(u, "description", "") or "",
                    "verified": getattr(u, "is_blue_verified", False),
                }
            )
            if len(users) >= count:
                return users[:count]

        if len(users) == prev_count:
            log.info(f"No new followings on page {page}, stopping pagination")
            break

        if not getattr(result, "next_cursor", None):
            break

        if page >= max_pages:
            log.warning(f"Reached max page limit ({max_pages}), stopping")
            break

        page += 1
        result = await result.next()

    return users


async def fetch_trends(
    client: Client,
    category: Literal[
        "trending", "for-you", "news", "sports", "entertainment"
    ] = "trending",
    count: int = 20,
) -> list[dict[str, Any]]:
    """Fetch trending topics from Twitter.

    Parameters
    ----------
    category : one of 'trending', 'news', 'sports', 'entertainment'
    count : max trends to fetch (default 20)
    """
    if category == "trending":
        try:
            place_trends = await client.get_place_trends(1)
            place_items = place_trends.get("trends", [])[:count]
            if place_items:
                log.info("Trending returned worldwide place trends (WOEID=1)")
                trends = [
                    {
                        "rank": i,
                        "name": getattr(trend, "name", "?"),
                        "tweets_count": getattr(trend, "tweet_volume", None) or "",
                        "domain": "Worldwide",
                        "grouped_trends": [],
                    }
                    for i, trend in enumerate(place_items, 1)
                ]
                return _prefer_global_trends(trends, min_keep=min(8, count))
            log.warning(
                "Worldwide place trends returned zero entries; falling back to X guide trends."
            )
        except Exception as exc:
            log.warning(
                f"Worldwide place trends failed ({exc}); falling back to X guide trends."
            )

    result: list[Any] = []
    attempts: tuple[dict[str, Any] | None, ...] = (
        None,
        {"candidate_source": "trends"},
        {"candidate_source": "for_you"},
    )
    for params in attempts:
        for attempt in range(2):
            result = await client.get_trends(
                category,
                count=count,
                retry=False,
                additional_request_params=params,
            )
            if result:
                if params:
                    log.info(
                        f"Trending returned data with additional params {params}"
                    )
                break
            log.warning(
                f"No trends returned for '{category}' on attempt {attempt + 1} "
                f"(params={params or 'default'})"
            )
        if result:
            break

    if not result:
        log.warning(
            "Trending guide API returned zero entries after default and candidate_source fallbacks. "
            "This usually means X returned an empty guide module for this account, region, proxy, or current session."
        )

    trends: list[dict[str, Any]] = []
    for i, trend in enumerate(result, 1):
        tweets_count = getattr(trend, "tweets_count", None) or ""
        domain = getattr(trend, "domain_context", None) or ""
        grouped = getattr(trend, "grouped_trends", []) or []
        trends.append(
            {
                "rank": i,
                "name": getattr(trend, "name", "?"),
                "tweets_count": tweets_count,
                "domain": domain,
                "grouped_trends": grouped,
            }
        )
    return _prefer_global_trends(trends, min_keep=min(8, count))


_RATE_LIMIT_BASE = 600  # initial backoff seconds for rate limits (10 min)
_RATE_LIMIT_MAX = 3600  # max backoff cap (1 hour)
_NETWORK_RETRIES = 3  # max retries for transient network errors
_NETWORK_BACKOFF = 5  # initial backoff seconds for network errors
_ACTION_RETRIES = 3  # max retries for non-rate-limit action errors
_ACTION_BACKOFF = 10  # initial backoff seconds for action errors
_CONSECUTIVE_FAIL_LIMIT = (
    5  # stop if this many consecutive failures (same error = systemic)
)

# --- List-add specific limits (Twitter 24h rolling window guard) ---
_LIST_ADD_SESSION_CAP = 200
_SPAM_GUARD_COOLDOWN_BASE = 120  # seconds; doubles each consecutive hit


async def _rate_limit_sleep(attempt: int, context: str) -> None:
    """Exponential backoff sleep for rate limiting."""
    wait = min(_RATE_LIMIT_BASE * (2**attempt), _RATE_LIMIT_MAX)
    log.warning(f"Rate limited ({context}); waiting {wait}s (attempt {attempt + 1})")
    await asyncio.sleep(wait)


async def _network_retry_sleep(attempt: int, context: str) -> None:
    """Short backoff for transient network errors (timeout, connection reset)."""
    wait = _NETWORK_BACKOFF * (2**attempt)  # 5s, 10s, 20s
    log.warning(
        f"Network error ({context}); retrying in {wait}s (attempt {attempt + 1})"
    )
    await asyncio.sleep(wait)


async def _resolve_user(client: Client, screen_name: str) -> Any | None:
    """Resolve a screen name to a User object, or None if not found.

    Retries on transient network errors (timeout, connection reset).
    Returns None for permanent failures (user not found / unavailable).
    """
    for attempt in range(_NETWORK_RETRIES):
        try:
            return await client.get_user_by_screen_name(screen_name)
        except (UserNotFound, UserUnavailable):
            log.warning(f"@{screen_name} not found or unavailable \u2014 skipping")
            return None
        except httpx.TransportError as exc:
            if attempt < _NETWORK_RETRIES - 1:
                await _network_retry_sleep(attempt, f"resolving @{screen_name}: {exc}")
            else:
                log.error(
                    f"Network error resolving @{screen_name} after {_NETWORK_RETRIES} retries: {exc}"
                )
                raise  # Let caller handle


async def batch_follow(
    client: Client,
    screen_names: Sequence[str],
    delay: float,
    on_progress: Callable[[str, str], None] | None = None,
) -> dict[str, list[Any]]:
    """Follow users by screen name with exponential backoff and skip logic.

    on_progress is called with (screen_name, status) after each item,
    where status is 'done', 'skipped', or 'failed'.
    """
    followed: list[str] = []
    skipped: list[str] = []
    failed: list[dict[str, str]] = []
    consecutive_fails = 0
    last_fail_error = ""

    for screen_name in screen_names:
        try:
            user = await _resolve_user(client, screen_name)
            if user is None:
                skipped.append(screen_name)
                if on_progress:
                    on_progress(screen_name, "skipped")
                continue

            # Check if already following (Twitter API data)
            already = False
            try:
                raw = getattr(user, "_data", None) or {}
                legacy = raw.get("legacy", {})
                already = bool(legacy.get("following", False))
            except Exception:
                pass

            if already:
                log.info(f"Already following @{screen_name} \u2014 skipping")
                skipped.append(screen_name)
                if on_progress:
                    on_progress(screen_name, "skipped")
                continue

            user_id = getattr(user, "id", None)
            if user_id is None:
                log.error(f"Cannot follow @{screen_name}: missing user id")
                failed.append({"screen_name": screen_name, "error": "missing user id"})
                if on_progress:
                    on_progress(screen_name, "failed")
                continue
            user_id_str: str = str(user_id)

            attempt = 0
            while attempt <= _ACTION_RETRIES:
                try:
                    log.info(f"Following @{screen_name}")
                    await _paced_twitter_call(
                        lambda: client.follow_user(user_id_str),
                        delay=delay,
                        context=f"follow @{screen_name}",
                    )
                    followed.append(screen_name)
                    if on_progress:
                        on_progress(screen_name, "done")
                    consecutive_fails = 0
                    break
                except TooManyRequests:
                    await _rate_limit_sleep(attempt, f"following @{screen_name}")
                    attempt += 1
                except Exception as exc:
                    err_type = type(exc).__name__
                    if attempt < _ACTION_RETRIES:
                        wait = _ACTION_BACKOFF * (2**attempt)
                        log.warning(
                            f"Error following @{screen_name} ({err_type}: {exc}); "
                            f"retrying in {wait}s (attempt {attempt + 1}/{_ACTION_RETRIES})"
                        )
                        await asyncio.sleep(wait)
                        attempt += 1
                    else:
                        log.error(
                            f"Failed to follow @{screen_name} after {_ACTION_RETRIES} retries: [{err_type}] {exc}"
                        )
                        failed.append(
                            {"screen_name": screen_name, "error": f"[{err_type}] {exc}"}
                        )
                        if on_progress:
                            on_progress(screen_name, "failed")
                        if str(exc) == last_fail_error:
                            consecutive_fails += 1
                        else:
                            consecutive_fails = 1
                            last_fail_error = str(exc)
                        break

        except Exception as exc:
            log.error(f"Unexpected error processing @{screen_name}: {exc}")
            failed.append({"screen_name": screen_name, "error": str(exc)})
            if on_progress:
                on_progress(screen_name, "failed")
            if str(exc) == last_fail_error:
                consecutive_fails += 1
            else:
                consecutive_fails = 1
                last_fail_error = str(exc)

        await asyncio.sleep(_jitter(delay))
        # Stop early if same error repeats — systemic issue
        if consecutive_fails >= _CONSECUTIVE_FAIL_LIMIT:
            log.error(
                f"Stopping: {consecutive_fails} consecutive failures with same error: "
                f"{last_fail_error}. Likely a systemic issue."
            )
            remaining = screen_names[screen_names.index(screen_name) + 1 :]
            for name in remaining:
                failed.append(
                    {
                        "screen_name": name,
                        "error": f"Skipped due to systemic failure: {last_fail_error}",
                    }
                )
                if on_progress:
                    on_progress(name, "failed")
            break

    return {"followed": followed, "skipped": skipped, "failed": failed}


async def batch_unfollow(
    client: Client,
    screen_names: Sequence[str],
    delay: float,
    on_progress: Callable[[str, str], None] | None = None,
) -> dict[str, list[Any]]:
    """Unfollow users by screen name with exponential backoff and skip logic.

    on_progress is called with (screen_name, status) after each item.
    """
    unfollowed: list[str] = []
    skipped: list[str] = []
    failed: list[dict[str, str]] = []
    consecutive_fails = 0
    last_fail_error = ""

    for screen_name in screen_names:
        try:
            user = await _resolve_user(client, screen_name)
            if user is None:
                skipped.append(screen_name)
                if on_progress:
                    on_progress(screen_name, "skipped")
                continue

            # Check if NOT following (nothing to unfollow)
            is_following = False
            try:
                raw = getattr(user, "_data", None) or {}
                legacy = raw.get("legacy", {})
                is_following = bool(legacy.get("following", False))
            except Exception:
                is_following = True  # assume following if can't check

            if not is_following:
                log.info(f"Not following @{screen_name} \u2014 skipping")
                skipped.append(screen_name)
                if on_progress:
                    on_progress(screen_name, "skipped")
                continue

            user_id = getattr(user, "id", None)
            if user_id is None:
                log.error(f"Cannot unfollow @{screen_name}: missing user id")
                failed.append({"screen_name": screen_name, "error": "missing user id"})
                if on_progress:
                    on_progress(screen_name, "failed")
                continue
            user_id_str: str = str(user_id)

            attempt = 0
            while attempt <= _ACTION_RETRIES:
                try:
                    log.info(f"Unfollowing @{screen_name}")
                    await _paced_twitter_call(
                        lambda: client.unfollow_user(user_id_str),
                        delay=delay,
                        context=f"unfollow @{screen_name}",
                    )
                    unfollowed.append(screen_name)
                    if on_progress:
                        on_progress(screen_name, "done")
                    consecutive_fails = 0
                    break
                except TooManyRequests:
                    await _rate_limit_sleep(attempt, f"unfollowing @{screen_name}")
                    attempt += 1
                except Exception as exc:
                    err_type = type(exc).__name__
                    if attempt < _ACTION_RETRIES:
                        wait = _ACTION_BACKOFF * (2**attempt)
                        log.warning(
                            f"Error unfollowing @{screen_name} ({err_type}: {exc}); "
                            f"retrying in {wait}s (attempt {attempt + 1}/{_ACTION_RETRIES})"
                        )
                        await asyncio.sleep(wait)
                        attempt += 1
                    else:
                        log.error(
                            f"Failed to unfollow @{screen_name} after {_ACTION_RETRIES} retries: [{err_type}] {exc}"
                        )
                        failed.append(
                            {"screen_name": screen_name, "error": f"[{err_type}] {exc}"}
                        )
                        if on_progress:
                            on_progress(screen_name, "failed")
                        if str(exc) == last_fail_error:
                            consecutive_fails += 1
                        else:
                            consecutive_fails = 1
                            last_fail_error = str(exc)
                        break

        except Exception as exc:
            log.error(f"Unexpected error processing @{screen_name}: {exc}")
            failed.append({"screen_name": screen_name, "error": str(exc)})
            if on_progress:
                on_progress(screen_name, "failed")
            if str(exc) == last_fail_error:
                consecutive_fails += 1
            else:
                consecutive_fails = 1
                last_fail_error = str(exc)

        await asyncio.sleep(_jitter(delay))
        # Stop early if same error repeats — systemic issue
        if consecutive_fails >= _CONSECUTIVE_FAIL_LIMIT:
            log.error(
                f"Stopping: {consecutive_fails} consecutive failures with same error: "
                f"{last_fail_error}. Likely a systemic issue."
            )
            remaining = screen_names[screen_names.index(screen_name) + 1 :]
            for name in remaining:
                failed.append(
                    {
                        "screen_name": name,
                        "error": f"Skipped due to systemic failure: {last_fail_error}",
                    }
                )
                if on_progress:
                    on_progress(name, "failed")
            break

    return {"unfollowed": unfollowed, "skipped": skipped, "failed": failed}


async def batch_add_to_list(
    client: Client,
    list_id: str,
    screen_names: Sequence[str],
    delay: float,
    on_progress: Callable[[str, str], None] | None = None,
) -> dict[str, list[Any]]:
    """Add users to a Twitter list with spam guard awareness.

    Twitter's list-add endpoint has a daily rolling window cap (~100-200 adds/day).
    When the spam guard triggers, Twitter silently drops add requests (HTTP 200 empty body).
    Instead of stopping, we extend the wait time exponentially and keep retrying.

    Strategy:
    - On spam guard hit: wait _SPAM_GUARD_COOLDOWN_BASE * 2^(hits-1) seconds
    - Keep retrying until session cap (_LIST_ADD_SESSION_CAP) or all users processed
    - Only stop on truly systemic errors (repeated non-spam failures)

    on_progress is called with (screen_name, status) after each item,
    where status is 'done', 'skipped', 'failed', or 'deferred'.
    """
    added: list[str] = []
    skipped: list[str] = []
    failed: list[dict[str, str]] = []
    consecutive_spam_guard = 0
    consecutive_fails = 0
    last_fail_error = ""

    def _defer_remaining(reason: str, start_idx: int) -> None:
        """Mark all remaining users as deferred for 24h retry."""
        remaining = screen_names[start_idx:]
        for name in remaining:
            failed.append({"screen_name": name, "error": reason})
            if on_progress:
                on_progress(name, "deferred")

    for i, screen_name in enumerate(screen_names):
        # --- Session cap check ---
        if len(added) >= _LIST_ADD_SESSION_CAP:
            log.warning(
                f"已达到单次会话添加上限 ({_LIST_ADD_SESSION_CAP})。"
                f"为避免触发 Twitter 反垃圾机制，剩余用户已标记为延迟处理。"
                f"请等待 24 小时后通过 checkpoint 文件继续。"
            )
            _defer_remaining(
                f"会话上限 ({_LIST_ADD_SESSION_CAP} adds)，请 24h 后重试",
                i,
            )
            break

        try:
            user = await _resolve_user(client, screen_name)
            if user is None:
                skipped.append(screen_name)
                if on_progress:
                    on_progress(screen_name, "skipped")
                continue

            user_id = getattr(user, "id", None)
            if user_id is None:
                log.error(f"Cannot add @{screen_name} to list: missing user id")
                failed.append({"screen_name": screen_name, "error": "missing user id"})
                if on_progress:
                    on_progress(screen_name, "failed")
                continue
            user_id_str: str = str(user_id)

            attempt = 0
            max_retries = 3
            while attempt <= max_retries:
                try:
                    log.info(
                        f"Adding @{screen_name} to list {list_id} ({len(added) + 1}/{_LIST_ADD_SESSION_CAP})"
                    )
                    await _paced_twitter_call(
                        lambda: client.add_list_member(list_id, user_id_str),
                        delay=delay,
                        context=f"add @{screen_name} to list {list_id}",
                    )
                    added.append(screen_name)
                    if on_progress:
                        on_progress(screen_name, "done")
                    consecutive_spam_guard = 0
                    consecutive_fails = 0
                    break
                except TooManyRequests:
                    wait = _RATE_LIMIT_BASE * (2**attempt)
                    log.warning(
                        f"Rate limited adding @{screen_name} (HTTP 429); "
                        f"waiting {wait}s"
                    )
                    await asyncio.sleep(wait)
                    attempt += 1
                except KeyError as exc:
                    if exc.args and exc.args[0] == "list":
                        consecutive_spam_guard += 1
                        cooldown = _SPAM_GUARD_COOLDOWN_BASE * (
                            2 ** (consecutive_spam_guard - 1)
                        )
                        cooldown = min(cooldown, 1800)  # cap at 30 min
                        log.warning(
                            f"Twitter 反垃圾机制触发 — @{screen_name} 添加被静默拒绝 "
                            f"(连续第 {consecutive_spam_guard} 次)。等待 {cooldown}s 后继续..."
                        )
                        await asyncio.sleep(cooldown)
                        attempt += 1
                    else:
                        raise
                except Exception as exc:
                    err_type = type(exc).__name__
                    if attempt < max_retries:
                        wait = _ACTION_BACKOFF * (2**attempt)
                        log.warning(
                            f"Error adding @{screen_name} ({err_type}: {exc}); "
                            f"retrying in {wait}s (attempt {attempt + 1}/{max_retries})"
                        )
                        await asyncio.sleep(wait)
                        attempt += 1
                    else:
                        err_msg = f"[{err_type}] {exc}"
                        log.error(f"Failed to add @{screen_name} to list: {err_msg}")
                        failed.append({"screen_name": screen_name, "error": err_msg})
                        if on_progress:
                            on_progress(screen_name, "failed")
                        if str(exc) == last_fail_error:
                            consecutive_fails += 1
                        else:
                            consecutive_fails = 1
                            last_fail_error = str(exc)
                        break

        except Exception as exc:
            err_type = type(exc).__name__
            log.error(f"Unexpected error processing @{screen_name}: [{err_type}] {exc}")
            failed.append({"screen_name": screen_name, "error": f"[{err_type}] {exc}"})
            if on_progress:
                on_progress(screen_name, "failed")
            if str(exc) == last_fail_error:
                consecutive_fails += 1
            else:
                consecutive_fails = 1
                last_fail_error = str(exc)

        # Stop early if same non-spam-guard error repeats
        if consecutive_fails >= _CONSECUTIVE_FAIL_LIMIT:
            log.error(
                f"Stopping: {consecutive_fails} consecutive failures with same error: "
                f"{last_fail_error}. This is likely a systemic issue "
                f"(list full, permissions, or API change)."
            )
            _defer_remaining(
                f"系统性错误: {last_fail_error}",
                i + 1,
            )
            break

        await asyncio.sleep(_jitter(delay))

    return {"added": added, "skipped": skipped, "failed": failed}


async def fetch_tweet_replies(
    client: Client,
    tweet_id: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    try:
        tweet = await client.get_tweet_by_id(tweet_id)
    except Exception as exc:
        log.warning(f"Failed to fetch tweet {tweet_id} for replies: {exc}")
        return []

    if tweet.replies is None:
        return []

    if not tweet.replies and not getattr(tweet.replies, "next_cursor", None):
        log.info(
            f"Tweet {tweet_id} has no inline reply entries from Twikit TweetDetail (reply_count={getattr(tweet, 'reply_count', 0)})"
        )
        return []

    if not tweet.replies and getattr(tweet.replies, "next_cursor", None):
        log.info(
            f"Tweet {tweet_id} has no inline reply entries on the first page, but a reply cursor exists; continuing pagination"
        )

    collected: dict[str, dict[str, Any]] = {}
    current_page = tweet.replies
    pages_fetched = 0

    while (
        current_page is not None
        and pages_fetched < 3
        and len(collected) < max(limit * 3, limit)
    ):
        pages_fetched += 1
        for reply in current_page:
            reply_id = str(getattr(reply, "id", "") or "")
            if not reply_id or reply_id in collected:
                continue

            user = getattr(reply, "user", None)
            author = getattr(user, "screen_name", "") or ""
            text = getattr(reply, "full_text", None) or getattr(reply, "text", "") or ""
            if not text:
                continue

            created_at = _tweet_created_at(reply)
            collected[reply_id] = {
                "id": reply_id,
                "author": author,
                "author_name": getattr(user, "name", "") or "",
                "text": text,
                "likes": _coerce_count(getattr(reply, "favorite_count", 0)),
                "retweets": _coerce_count(getattr(reply, "retweet_count", 0)),
                "created_at": created_at.isoformat() if created_at else None,
            }

        next_cursor = getattr(current_page, "next_cursor", None)
        if not next_cursor or len(collected) >= max(limit * 2, limit):
            break

        try:
            current_page = await current_page.next()
        except Exception as exc:
            log.warning(f"Failed to fetch more replies for tweet {tweet_id}: {exc}")
            break

    replies = sorted(
        collected.values(),
        key=lambda reply: (reply["likes"], reply["retweets"]),
        reverse=True,
    )

    if not replies and getattr(tweet, "reply_count", 0):
        log.info(
            f"Tweet {tweet_id} reports reply_count={getattr(tweet, 'reply_count', 0)} but Twikit returned no reply entries after {pages_fetched} page(s)"
        )

    return replies[:limit]


def save_tweets(
    tweets: Sequence[dict[str, Any]],
    output_path: str | Path,
    source: str,
    filter_info: dict[str, datetime | None],
) -> None:
    """Save fetched tweets to a JSON file with metadata and UTC filters."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "filter": {
            "since": _datetime_to_iso(filter_info.get("since")),
            "until": _datetime_to_iso(filter_info.get("until")),
        },
        "count": len(tweets),
        "tweets": list(tweets),
    }

    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)

    log.info(f"Saved {len(tweets)} tweets to {path}")
