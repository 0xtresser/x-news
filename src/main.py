"""CLI entry point for x-news — Twitter/X assistant toolkit."""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
from datetime import datetime, timezone
from typing import Any

from src.config import settings, setup_logging, log


# ---------------------------------------------------------------------------
# Date parsing helper
# ---------------------------------------------------------------------------


def _parse_date(value: str) -> datetime:
    """Parse YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS into a UTC-aware datetime."""
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(value, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(
        f"Invalid date format: {value!r}. Use YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS"
    )


# ---------------------------------------------------------------------------
# Auth helpers (shared by multiple commands)
# ---------------------------------------------------------------------------


async def _get_client():
    from src.auth import create_client

    return await create_client()


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


async def cmd_setup_cookies(args: argparse.Namespace) -> None:
    """Extract Twitter cookies automatically via Brave, or show manual guide."""
    from src.auth import validate_cookie_file

    if validate_cookie_file():
        print(
            "\nCookies already configured! Run '.venv/bin/python -m src.main login' to verify.\n"
        )
        return

    if not args.manual:
        try:
            from src.auth import extract_cookies_with_brave

            await extract_cookies_with_brave()
            return
        except ImportError:
            print(
                "  Playwright not installed. "
                "Install for auto-extraction:\n"
                "    .venv/bin/pip install playwright\n"
            )
        except RuntimeError as e:
            log.warning(f"Automated extraction failed: {e}")
        except Exception as e:
            log.error(f"Unexpected error during extraction: {e}")

        print("  Falling back to manual setup guide...\n")

    from src.auth import print_cookie_setup_guide

    print_cookie_setup_guide()


async def cmd_login(args: argparse.Namespace) -> None:
    """Verify Twitter session is working."""
    from src.auth import validate_cookie_file

    validate_cookie_file()
    await _get_client()
    log.info("Login successful! Session is valid.")


async def cmd_lists(args: argparse.Namespace) -> None:
    """Show the authenticated user's Twitter lists with IDs."""
    client = await _get_client()
    result = await client.get_lists()

    lists = [item for item in result]
    if not lists:
        print("\n  No lists found.\n")
        return

    print()
    print(f"  {'Name':<35} {'ID':<22} {'Members':>7}  {'Mode':<8} Description")
    print(f"  {'─' * 34}  {'─' * 21}  {'─' * 7}  {'─' * 7}  {'─' * 30}")

    for li in lists:
        name = getattr(li, "name", "?")
        list_id = getattr(li, "id", "?")
        members = getattr(li, "member_count", 0) or 0
        mode = getattr(li, "mode", "?")
        desc = getattr(li, "description", "") or ""
        if len(desc) > 30:
            desc = desc[:27] + "..."
        if len(name) > 34:
            name = name[:31] + "..."
        print(f"  {name:<35} {list_id:<22} {members:>7}  {mode:<8} {desc}")

    print(f"\n  Total: {len(lists)} lists\n")


async def cmd_list_tweets(args: argparse.Namespace) -> None:
    """Fetch tweets from a Twitter list."""
    from src.twitter import fetch_list_tweets, save_tweets

    client = await _get_client()

    tweets = await fetch_list_tweets(
        client,
        list_id=args.list_id,
        since=args.since,
        until=args.until,
        limit=args.limit,
    )

    _display_tweets(tweets)

    if args.output:
        save_tweets(
            tweets,
            output_path=args.output,
            source=f"list:{args.list_id}",
            filter_info={"since": args.since, "until": args.until},
        )


async def cmd_timeline(args: argparse.Namespace) -> None:
    """Fetch the home timeline (Following feed)."""
    from src.twitter import fetch_timeline, save_tweets

    client = await _get_client()

    tweets = await fetch_timeline(
        client,
        since=args.since,
        until=args.until,
        limit=args.limit,
    )

    _display_tweets(tweets)

    if args.output:
        save_tweets(
            tweets,
            output_path=args.output,
            source="timeline",
            filter_info={"since": args.since, "until": args.until},
        )


async def cmd_follow(args: argparse.Namespace) -> None:
    """Batch follow users with checkpoint support for file-based input."""
    from src.twitter import batch_follow

    checkpoint = _maybe_checkpoint(args)
    if checkpoint:
        names = checkpoint.pending
        if not names:
            s = checkpoint.summary
            print(
                f"\nAll {s.get('done', 0) + s.get('skipped', 0)} users already processed."
            )
            return
    else:
        names = _collect_usernames(args)

    if not names:
        print("No usernames provided. Use positional args or --file.")
        sys.exit(1)

    client = await _get_client()
    result = await batch_follow(
        client,
        names,
        delay=args.delay,
        on_progress=checkpoint.update if checkpoint else None,
    )

    print(f"\nFollowed: {len(result['followed'])}")
    if result.get("skipped"):
        print(f"Skipped:  {len(result['skipped'])} (not found or already following)")
    if result["failed"]:
        print(f"Failed:   {len(result['failed'])}")
        for item in result["failed"]:
            print(f"  @{item['screen_name']}: {item['error']}")
    if checkpoint:
        _print_checkpoint_summary(checkpoint)


async def cmd_unfollow(args: argparse.Namespace) -> None:
    """Batch unfollow users with checkpoint support."""
    from src.twitter import batch_unfollow

    checkpoint = _maybe_checkpoint(args)
    if checkpoint:
        names = checkpoint.pending
        if not names:
            s = checkpoint.summary
            print(
                f"\nAll {s.get('done', 0) + s.get('skipped', 0)} users already processed."
            )
            return
    else:
        names = _collect_usernames(args)

    if not names:
        print("No usernames provided. Use positional args or --file.")
        sys.exit(1)

    client = await _get_client()
    result = await batch_unfollow(
        client,
        names,
        delay=args.delay,
        on_progress=checkpoint.update if checkpoint else None,
    )

    print(f"\nUnfollowed: {len(result['unfollowed'])}")
    if result.get("skipped"):
        print(f"Skipped:    {len(result['skipped'])} (not found or not following)")
    if result["failed"]:
        print(f"Failed:     {len(result['failed'])}")
        for item in result["failed"]:
            print(f"  @{item['screen_name']}: {item['error']}")
    if checkpoint:
        _print_checkpoint_summary(checkpoint)


async def cmd_add_to_list(args: argparse.Namespace) -> None:
    """Add users to a Twitter list with checkpoint support."""
    from src.twitter import batch_add_to_list

    checkpoint = _maybe_checkpoint(args)
    if checkpoint:
        names = checkpoint.pending
        if not names:
            s = checkpoint.summary
            print(
                f"\nAll {s.get('done', 0) + s.get('skipped', 0)} users already processed."
            )
            return
    else:
        names = _collect_usernames(args)

    if not names:
        print("No usernames provided. Use positional args or --file.")
        sys.exit(1)

    client = await _get_client()
    result = await batch_add_to_list(
        client,
        list_id=args.list_id,
        screen_names=names,
        delay=args.delay,
        on_progress=checkpoint.update if checkpoint else None,
    )

    # Separate deferred (spam guard / session cap) from real failures
    deferred = [
        x
        for x in result["failed"]
        if "24h" in x.get("error", "") or "反垃圾" in x.get("error", "")
    ]
    real_failed = [x for x in result["failed"] if x not in deferred]

    print(f"\nAdded to list {args.list_id}: {len(result['added'])}")
    if result.get("skipped"):
        print(f"Skipped:  {len(result['skipped'])} (not found)")
    if deferred:
        print(f"Deferred: {len(deferred)} (反垃圾机制/会话上限，请 24h 后重试)")
    if real_failed:
        print(f"Failed:   {len(real_failed)}")
        for item in real_failed:
            print(f"  @{item['screen_name']}: {item['error']}")
    if checkpoint:
        _print_checkpoint_summary(checkpoint)


async def cmd_analyze(args: argparse.Namespace) -> None:
    """Analyse tweets from a JSON file with AI."""
    from src.ai_analyzer import analyze_tweets_from_file

    await analyze_tweets_from_file(
        input_path=args.input,
        output_path=args.output,
        batch_size=args.batch_size,
    )


async def cmd_discover(args: argparse.Namespace) -> None:
    """Search Twitter for trending content by topic or custom query."""
    from src.twitter import search_tweets, save_tweets

    client = await _get_client()

    # --query overrides --topic
    topic = args.query if args.query else (args.topic or "all")
    label = args.query if args.query else topic

    tweets = await search_tweets(
        client,
        topic=topic,
        since=args.since,
        until=args.until,
        limit=args.limit,
        sort=args.sort,
        min_faves=args.min_faves,
    )

    _display_tweets(tweets)

    if args.output:
        save_tweets(
            tweets,
            output_path=args.output,
            source=f"search:{label}",
            filter_info={"since": args.since, "until": args.until},
        )


async def cmd_evaluate(args: argparse.Namespace) -> None:
    """Evaluate KOL quality based on recent tweets with AI analysis."""
    from src.twitter import fetch_user_tweets, _resolve_user
    from src.ai_analyzer import evaluate_kol

    client = await _get_client()

    log.info(f"Fetching @{args.user}'s recent {args.count} tweets...")
    tweets = await fetch_user_tweets(client, args.user, count=args.count)
    if not tweets:
        print(f"\n  No tweets found for @{args.user}.\n")
        return

    _display_tweets(tweets)

    user_obj = await _resolve_user(client, args.user)
    followers = 0
    bio = ""
    if user_obj:
        followers = getattr(user_obj, "followers_count", 0) or 0
        bio = getattr(user_obj, "description", "") or ""

    log.info(f"Evaluating @{args.user} with AI...")
    await evaluate_kol(
        tweets=tweets,
        screen_name=args.user,
        output_path=args.output,
        followers_count=followers,
        bio=bio,
    )


async def cmd_followings(args: argparse.Namespace) -> None:
    """Show who a KOL is following."""
    from src.twitter import fetch_user_following

    client = await _get_client()

    log.info(f"Fetching @{args.user}'s followings (limit {args.limit})...")
    users = await fetch_user_following(client, args.user, count=args.limit)
    if not users:
        print(f"\n  No followings found for @{args.user}.\n")
        return

    print()
    print(f"  @{args.user} is following {len(users)} users:\n")
    print(
        f"  {'Handle':<22} {'Name':<25} {'Followers':>10}  {'Following':>10}  {'V':>1}  Description"
    )
    print(f"  {'─' * 21}  {'─' * 24}  {'─' * 10}  {'─' * 10}  {'─'}  {'─' * 30}")

    for u in users:
        handle = u.get("screen_name", "?")
        name = u.get("name", "")
        if len(name) > 24:
            name = name[:21] + "..."
        followers = _safe_int(u.get("followers_count", 0))
        following = _safe_int(u.get("following_count", 0))
        verified = "✓" if u.get("verified") else " "
        desc = (u.get("description", "") or "").replace("\n", " ")
        if len(desc) > 30:
            desc = desc[:27] + "..."
        print(
            f"  @{handle:<21} {name:<25} {followers:>10,}  {following:>10,}  {verified}  {desc}"
        )

    print(f"\n  Total: {len(users)} followings\n")
    if args.output:
        import json
        from pathlib import Path

        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "user": args.user,
                    "count": len(users),
                    "followings": users,
                },
                f,
                indent=2,
                ensure_ascii=False,
            )
        log.info(f"Saved followings to {path}")


async def cmd_trending(args: argparse.Namespace) -> None:
    """Show trending topics on Twitter."""
    from src.twitter import fetch_trends

    client = await _get_client()

    log.info(
        f"Fetching trending topics (category={args.category}, count={args.count})..."
    )
    trends = await fetch_trends(client, category=args.category, count=args.count)
    if not trends:
        print("\n  No trending topics found.\n")
        return

    print()
    cat_label = args.category.capitalize()
    print(f"  Twitter Trending — {cat_label}:\n")
    print(f"  {'#':<4} {'Topic':<35} {'Tweets':>14}  Domain")
    print(f"  {'─' * 3}  {'─' * 34}  {'─' * 14}  {'─' * 25}")

    for t in trends:
        rank = t["rank"]
        name = t["name"]
        if len(name) > 34:
            name = name[:31] + "..."
        tweets_count = t.get("tweets_count") or "—"
        domain = t.get("domain") or ""
        print(f"  {rank:<4} {name:<35} {str(tweets_count):>14}  {domain}")
        if t.get("grouped_trends"):
            for sub_name in t["grouped_trends"][:3]:
                print(f"       └─ {sub_name}")

    print(f"\n  Total: {len(trends)} trending topics\n")
    if args.output:
        import json
        from pathlib import Path

        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "category": args.category,
                    "count": len(trends),
                    "trends": trends,
                },
                f,
                indent=2,
                ensure_ascii=False,
            )
        log.info(f"Saved trends to {path}")


async def cmd_monitor(args: argparse.Namespace) -> None:
    """Periodically check multiple sources for new tweets and trends."""
    import json
    from pathlib import Path
    from src.twitter import (
        fetch_trends,
        search_tweets,
        fetch_timeline,
        fetch_list_tweets,
        save_tweets,
        TOPIC_QUERIES,
    )

    client = await _get_client()
    seen_ids: set[str] = set()  # tweet IDs already displayed
    round_num = 0
    output_dir = Path(args.output_dir) if args.output_dir else None
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)

    # Parse which topics to check
    topics = (
        [t.strip() for t in args.topics.split(",")]
        if args.topics
        else list(TOPIC_QUERIES.keys())
    )
    list_ids = [lid.strip() for lid in args.lists.split(",")] if args.lists else []

    log.info(
        f"Monitor started: interval={args.interval}s, topics={topics}, "
        f"lists={list_ids}, timeline={not args.no_timeline}"
    )
    print(f"\n  Monitor running (Ctrl+C to stop). Checking every {args.interval}s.\n")

    try:
        while True:
            round_num += 1
            round_start = datetime.now(timezone.utc)
            new_tweets: list[dict[str, Any]] = []
            log.info(f"=== Monitor round {round_num} ===")

            # 1. Trending topics
            try:
                trends = await fetch_trends(client, category="trending", count=20)
                if trends and round_num == 1:
                    print(f"  \u2501\u2501 Trending \u2501\u2501")
                    for t in trends[:10]:
                        tc = t.get("tweets_count") or "\u2014"
                        print(
                            f"    {t['rank']:<3} {t['name']:<30} {str(tc):>14}  {t.get('domain', '')}"
                        )
                    print()
                elif trends:
                    # Just log, don't repeat full table
                    names = [t["name"] for t in trends[:5]]
                    log.info(f"Top trends: {', '.join(names)}")
            except Exception as exc:
                log.warning(f"Trending fetch failed: {exc}")

            # 2. Search each topic
            for topic in topics:
                try:
                    tweets = await search_tweets(
                        client,
                        topic=topic,
                        since=None,
                        until=None,
                        limit=args.limit,
                        sort="top",
                        min_faves=args.min_faves,
                    )
                    fresh = [t for t in tweets if t["id"] not in seen_ids]
                    for t in fresh:
                        seen_ids.add(t["id"])
                    new_tweets.extend(fresh)
                except Exception as exc:
                    log.warning(f"Search ({topic}) failed: {exc}")

            # 3. Timeline
            if not args.no_timeline:
                try:
                    tweets = await fetch_timeline(
                        client,
                        since=None,
                        until=None,
                        limit=args.limit,
                    )
                    fresh = [t for t in tweets if t["id"] not in seen_ids]
                    for t in fresh:
                        seen_ids.add(t["id"])
                    new_tweets.extend(fresh)
                except Exception as exc:
                    log.warning(f"Timeline fetch failed: {exc}")

            # 4. Lists
            for lid in list_ids:
                try:
                    tweets = await fetch_list_tweets(
                        client,
                        list_id=lid,
                        since=None,
                        until=None,
                        limit=args.limit,
                    )
                    fresh = [t for t in tweets if t["id"] not in seen_ids]
                    for t in fresh:
                        seen_ids.add(t["id"])
                    new_tweets.extend(fresh)
                except Exception as exc:
                    log.warning(f"List {lid} fetch failed: {exc}")

            # Display new tweets
            if new_tweets:
                # Sort by engagement (likes + retweets)
                new_tweets.sort(
                    key=lambda t: _safe_int(t.get("likes", 0))
                    + _safe_int(t.get("retweets", 0)),
                    reverse=True,
                )
                print(
                    f"  \u2501\u2501 Round {round_num}: {len(new_tweets)} new tweets (total tracked: {len(seen_ids)}) \u2501\u2501\n"
                )
                for t in new_tweets[:30]:
                    author = t.get("author", "?")
                    text = (t.get("text", "") or "").replace("\n", " ")
                    if len(text) > 70:
                        text = text[:67] + "..."
                    likes = _safe_int(t.get("likes", 0))
                    rts = _safe_int(t.get("retweets", 0))
                    src = t.get("source", "")
                    print(
                        f"    @{author:<16} [{likes:>4}\u2665 {rts:>3}\u21bb]  {text}  ({src})"
                    )
                if len(new_tweets) > 30:
                    print(f"    ... and {len(new_tweets) - 30} more")
                print()

                # Save round results
                if output_dir:
                    ts = round_start.strftime("%Y%m%d_%H%M%S")
                    out_path = output_dir / f"monitor_{ts}.json"
                    save_tweets(
                        new_tweets,
                        out_path,
                        source="monitor",
                        filter_info={"since": None, "until": None},
                    )
            else:
                log.info(f"Round {round_num}: no new tweets")

            # Wait for next round
            log.info(f"Next check in {args.interval}s...")
            await asyncio.sleep(args.interval)

    except KeyboardInterrupt:
        print(
            f"\n  Monitor stopped after {round_num} rounds. Tracked {len(seen_ids)} unique tweets.\n"
        )


async def cmd_check_hyper_kol(args: argparse.Namespace) -> None:
    """Check HyperLiquid relevance for a list of KOL accounts."""
    import json as _json
    from pathlib import Path
    from src.twitter import fetch_user_tweets, score_hl_relevance, _resolve_user

    client = await _get_client()

    handles = _parse_kol_file(args.file)
    if not handles:
        print("No handles found in input file.")
        sys.exit(1)

    log.info(
        f"Checking {len(handles)} accounts for HyperLiquid relevance (tweets_per_kol={args.count})..."
    )

    results: list[dict[str, Any]] = []
    for i, handle in enumerate(handles):
        log.info(f"[{i + 1}/{len(handles)}] @{handle}")
        if i > 0:
            await asyncio.sleep(args.delay * random.uniform(0.5, 1.5))
        try:
            tweets = await fetch_user_tweets(client, handle, count=args.count)
        except Exception as exc:
            log.warning(f"  Failed to fetch tweets for @{handle}: {exc}")
            results.append(
                {
                    "handle": handle,
                    "name": handle,
                    "followers": 0,
                    "hl_tweets": 0,
                    "total_tweets": 0,
                    "ratio": 0.0,
                    "error": str(exc),
                }
            )
            continue

        hl = score_hl_relevance(tweets)

        user_obj = await _resolve_user(client, handle)
        followers = 0
        display_name = handle
        if user_obj:
            followers = _safe_int(getattr(user_obj, "followers_count", 0))
            display_name = getattr(user_obj, "name", handle) or handle

        results.append(
            {
                "handle": handle,
                "name": display_name,
                "followers": followers,
                "hl_tweets": hl["hl_tweets"],
                "total_tweets": hl["total_tweets"],
                "ratio": hl["ratio"],
            }
        )

        tag = f"{hl['hl_tweets']}/{hl['total_tweets']}"
        pct = f"{hl['ratio']:.0%}"
        print(
            f"  @{handle:<25s} {display_name[:20]:<20s} fol={followers:>8,}  HL={tag:>5s} ({pct})"
        )

    results.sort(
        key=lambda r: (r["ratio"], r["hl_tweets"], r["followers"]), reverse=True
    )

    print(f"\n{'=' * 100}")
    print(
        f"{'#':>3} {'Handle':25s} {'Name':22s} {'Followers':>10} {'HL/N':>6} {'Ratio':>7}"
    )
    print(f"{'-' * 100}")
    for idx, r in enumerate(results, 1):
        if r.get("error"):
            print(
                f"{idx:3d}  @{r['handle']:24s} {'ERROR':22s} {'':>10} {'':>6} {'':>7}  {r['error'][:40]}"
            )
        else:
            print(
                f"{idx:3d}  @{r['handle']:24s} {r['name'][:22]:22s} {r['followers']:>10,} {r['hl_tweets']:2d}/{r['total_tweets']:2d}  {r['ratio']:>6.0%}"
            )

    hl_any = sum(1 for r in results if r["hl_tweets"] > 0)
    hl_20 = sum(1 for r in results if r["ratio"] >= 0.20)
    print(
        f"\nSummary: {len(results)} accounts checked, {hl_any} mentioned HL, {hl_20} with ≥20% HL content"
    )

    output_path = args.output or args.file.rsplit(".", 1)[0] + "_hl_scored.md"
    _write_hl_report(results, output_path)
    log.info(f"Report saved to {output_path}")


def _parse_kol_file(filepath: str) -> list[str]:
    handles: list[str] = []
    seen: set[str] = set()
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            token = line.split("|")[0].strip().lstrip("@").strip()
            if not token:
                continue
            lower = token.lower()
            if lower not in seen:
                seen.add(lower)
                handles.append(token)
    return handles


def _write_hl_report(results: list[dict[str, Any]], path: str) -> None:
    from pathlib import Path

    lines = [
        "# HyperLiquid KOL Relevance Report",
        "",
        f"> Accounts checked: {len(results)}",
        f"> Scoring: recent tweets checked per account, matched against HyperLiquid ecosystem keywords",
        "",
        "| # | Handle | Name | Followers | HL Tweets | Total | Ratio |",
        "|---|--------|------|-----------|-----------|-------|-------|",
    ]

    for i, r in enumerate(results, 1):
        if r.get("error"):
            lines.append(
                f"| {i} | @{r['handle']} | ERROR | — | — | — | {r['error'][:30]} |"
            )
        else:
            pct = f"{r['ratio']:.0%}"
            fol = f"{r['followers']:,}"
            lines.append(
                f"| {i} | @{r['handle']} | {r['name'][:25]} | {fol} | {r['hl_tweets']} | {r['total_tweets']} | **{pct}** |"
            )

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")


async def cmd_scan_followings_hl(args: argparse.Namespace) -> None:
    """Scan followings of multiple accounts and find HyperLiquid-related ones."""
    import json as _json
    from pathlib import Path
    from src.twitter import fetch_user_following, is_hl_related

    client = await _get_client()

    handles = _parse_kol_file(args.file)
    if not handles:
        print("No handles found in input file.")
        sys.exit(1)

    log.info(
        f"Scanning followings of {len(handles)} accounts for HL-related accounts..."
    )

    hl_bio_keywords = [
        "hyperliquid",
        "hype",
        "$hype",
        "hyperev",
        "hyperevm",
        "hypurr",
        "hlp",
        "hyper foundation",
        "hype/acc",
        "perp dex",
        "jeff yan",
    ]

    def _is_hl_bio(name: str, description: str) -> bool:
        combined = (name + " " + description).lower()
        return any(kw in combined for kw in hl_bio_keywords)

    output_path = args.output or args.file.rsplit(".", 1)[0] + "_hl_followings.md"
    json_path = output_path.rsplit(".", 1)[0] + ".json"
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    all_hl_accounts: dict[str, dict[str, Any]] = {}
    scanned_count = 0

    def _flush_report() -> None:
        results = sorted(
            all_hl_accounts.values(),
            key=lambda x: (len(x["found_via"]), x["followers"]),
            reverse=True,
        )
        lines = [
            "# HyperLiquid-Related Accounts (from Followings Scan)",
            "",
            f"> Scanned {scanned_count}/{len(handles)} seed accounts so far",
            f"> Found {len(results)} accounts with HL keywords in name/bio",
            f"> Keywords: {', '.join(hl_bio_keywords)}",
            "",
            "| # | Handle | Name | Followers | Found Via | Description |",
            "|---|--------|------|-----------|-----------|-------------|",
        ]
        for idx, r in enumerate(results, 1):
            via_str = ", ".join(f"@{v}" for v in r["found_via"][:5])
            if len(r["found_via"]) > 5:
                via_str += f" +{len(r['found_via']) - 5} more"
            desc = r["description"][:60].replace("\n", " ").replace("|", "/")
            fol = f"{r['followers']:,}"
            lines.append(
                f"| {idx} | @{r['handle']} | {r['name'][:25]} | {fol} | {via_str} | {desc} |"
            )
        Path(output_path).write_text("\n".join(lines), encoding="utf-8")
        with open(json_path, "w", encoding="utf-8") as jf:
            _json.dump(results, jf, ensure_ascii=False, indent=2)

    for i, handle in enumerate(handles):
        log.info(f"[{i + 1}/{len(handles)}] Fetching followings for @{handle}")
        if i > 0:
            await asyncio.sleep(args.delay * random.uniform(0.5, 1.5))

        try:
            followings = await fetch_user_following(
                client, handle, count=args.max_followings
            )
        except Exception as exc:
            log.warning(f"  Failed to fetch followings for @{handle}: {exc}")
            scanned_count += 1
            _flush_report()
            continue

        hl_found = 0
        for f in followings:
            sn = f.get("screen_name", "")
            name = f.get("name", "")
            desc = f.get("description", "")
            if not sn:
                continue
            if _is_hl_bio(name, desc):
                hl_found += 1
                if sn not in all_hl_accounts:
                    all_hl_accounts[sn] = {
                        "handle": sn,
                        "name": name,
                        "followers": f.get("followers_count", 0),
                        "following": f.get("following_count", 0),
                        "description": desc[:200],
                        "verified": f.get("verified", False),
                        "found_via": [handle],
                    }
                else:
                    if handle not in all_hl_accounts[sn]["found_via"]:
                        all_hl_accounts[sn]["found_via"].append(handle)

        scanned_count += 1
        print(
            f"  @{handle:<25s} followings={len(followings):>4}  "
            f"HL accounts found: {hl_found}  "
            f"(total unique HL: {len(all_hl_accounts)})"
        )
        _flush_report()

    results = sorted(
        all_hl_accounts.values(),
        key=lambda x: (len(x["found_via"]), x["followers"]),
        reverse=True,
    )

    print(f"\n{'=' * 110}")
    print(f"HL-RELATED ACCOUNTS FOUND: {len(results)}")
    print(f"{'=' * 110}")
    print(
        f"{'#':>3} {'Handle':25s} {'Name':22s} {'Followers':>10} {'Found via':>10} "
        f"Description"
    )
    print(f"{'-' * 110}")
    for idx, r in enumerate(results, 1):
        via = f"{len(r['found_via'])} sources"
        desc = r["description"][:45].replace("\n", " ")
        print(
            f"{idx:3d}  @{r['handle']:24s} {r['name'][:22]:22s} "
            f"{r['followers']:>10,} {via:>10s} {desc}"
        )

    log.info(f"Report saved to {output_path}")
    log.info(f"JSON saved to {json_path}")
    print(
        f"\nSummary: scanned {scanned_count}/{len(handles)} accounts, "
        f"found {len(results)} HL-related accounts"
    )


async def cmd_hotspot(args: argparse.Namespace) -> None:
    """Aggregate tweets from multiple sources and cluster into events with AI."""
    import json as _json
    from src.ai_analyzer import aggregate_hotspots

    all_tweets: list[dict[str, Any]] = []

    # Mode 1: Load from existing JSON files
    if args.input:
        for fpath in args.input:
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = _json.load(f)
                tweets = data.get("tweets", [])
                all_tweets.extend(tweets)
                log.info(f"Loaded {len(tweets)} tweets from {fpath}")
            except Exception as exc:
                log.error(f"Failed to load {fpath}: {exc}")
    else:
        # Mode 2: Live fetch from multiple sources
        from src.twitter import (
            fetch_trends,
            search_tweets,
            fetch_timeline,
            fetch_list_tweets,
            TOPIC_QUERIES,
        )

        client = await _get_client()

        # Search all topic presets
        topics = (
            [t.strip() for t in args.topics.split(",")]
            if args.topics
            else list(TOPIC_QUERIES.keys())
        )
        for topic in topics:
            try:
                tweets = await search_tweets(
                    client,
                    topic=topic,
                    since=None,
                    until=None,
                    limit=args.limit,
                    sort="top",
                    min_faves=args.min_faves,
                )
                all_tweets.extend(tweets)
                log.info(f"Search ({topic}): {len(tweets)} tweets")
            except Exception as exc:
                log.warning(f"Search ({topic}) failed: {exc}")

        # Timeline
        if not args.no_timeline:
            try:
                tweets = await fetch_timeline(
                    client,
                    since=None,
                    until=None,
                    limit=args.limit,
                )
                all_tweets.extend(tweets)
                log.info(f"Timeline: {len(tweets)} tweets")
            except Exception as exc:
                log.warning(f"Timeline failed: {exc}")

        # Lists
        if args.lists:
            for lid in [x.strip() for x in args.lists.split(",")]:
                try:
                    tweets = await fetch_list_tweets(
                        client,
                        list_id=lid,
                        since=None,
                        until=None,
                        limit=args.limit,
                    )
                    all_tweets.extend(tweets)
                    log.info(f"List {lid}: {len(tweets)} tweets")
                except Exception as exc:
                    log.warning(f"List {lid} failed: {exc}")

    if not all_tweets:
        print("\n  No tweets collected. Nothing to analyze.\n")
        return

    log.info(
        f"Total: {len(all_tweets)} tweets collected. Running AI hotspot analysis..."
    )
    await aggregate_hotspots(
        tweets=all_tweets,
        output_path=args.output,
    )


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------


def _display_tweets(tweets: list[dict[str, Any]]) -> None:
    """Print a short tweet summary table to the console."""
    if not tweets:
        print("\n  No tweets found.\n")
        return

    print(f"\n  Fetched {len(tweets)} tweets:\n")
    for t in tweets[:50]:  # Show first 50
        author = t.get("author", "?")
        text = t.get("text", "")
        if len(text) > 80:
            text = text[:77] + "..."
        text = text.replace("\n", " ")
        created = (t.get("created_at") or "")[:16]
        likes = _safe_int(t.get("likes", 0))
        rts = _safe_int(t.get("retweets", 0))
        print(f"  {created}  @{author:<16} [{likes:>4}♥ {rts:>3}↻]  {text}")

    if len(tweets) > 50:
        print(f"\n  ... and {len(tweets) - 50} more (use --output to save all)")
    print()


def _maybe_checkpoint(args: argparse.Namespace):
    """Return a CheckpointFile if --file is used, else None."""
    file_path = getattr(args, "file", None)
    if not file_path:
        return None
    from src.checkpoint import CheckpointFile

    return CheckpointFile(file_path)


def _print_checkpoint_summary(checkpoint) -> None:
    """Print checkpoint file status summary."""
    s = checkpoint.summary
    parts = []
    for key in ("done", "skipped", "failed", "pending"):
        count = s.get(key, 0)
        if count > 0:
            parts.append(f"{key}: {count}")
    print(f"\nCheckpoint ({checkpoint.path.name}): {', '.join(parts)}")
    pending = s.get("pending", 0)
    if pending > 0:
        print(f"  Re-run the same command to resume the remaining {pending} users.")


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _collect_usernames(args: argparse.Namespace) -> list[str]:
    """Collect usernames from positional args and --file."""
    names: list[str] = list(args.users) if args.users else []

    if args.file:
        try:
            with open(args.file, "r", encoding="utf-8") as f:
                for line in f:
                    name = line.strip().lstrip("@")
                    if name and not name.startswith("#"):
                        names.append(name)
        except OSError as e:
            log.error(f"Failed to read user file: {e}")
            sys.exit(1)

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for n in names:
        lower = n.lower()
        if lower not in seen:
            seen.add(lower)
            unique.append(n)

    return unique


# ---------------------------------------------------------------------------
# CLI parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="x-news",
        description="CLI toolkit for Twitter/X — fetch tweets, follow/unfollow, AI analysis",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- setup-cookies ---
    p = sub.add_parser(
        "setup-cookies", help="Set up Twitter auth (auto via Brave, or --manual)"
    )
    p.add_argument(
        "--manual",
        action="store_true",
        help="Show manual cookie guide instead of auto-extraction",
    )

    # --- login ---
    sub.add_parser("login", help="Verify Twitter session is working")

    # --- lists ---
    sub.add_parser("lists", help="Show your Twitter lists with IDs")

    # --- list-tweets ---
    p = sub.add_parser("list-tweets", help="Fetch tweets from a Twitter list")
    p.add_argument("list_id", help="Twitter list ID")
    p.add_argument(
        "--since", type=_parse_date, default=None, help="Start date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--until", type=_parse_date, default=None, help="End date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--limit", type=int, default=200, help="Max tweets to fetch (default: 200)"
    )
    p.add_argument("--output", "-o", default=None, help="Save tweets to JSON file")

    # --- timeline ---
    p = sub.add_parser("timeline", help="Fetch home timeline (Following feed)")
    p.add_argument(
        "--since", type=_parse_date, default=None, help="Start date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--until", type=_parse_date, default=None, help="End date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--limit", type=int, default=200, help="Max tweets to fetch (default: 200)"
    )
    p.add_argument("--output", "-o", default=None, help="Save tweets to JSON file")

    # --- follow ---
    p = sub.add_parser("follow", help="Batch follow users")
    p.add_argument("users", nargs="*", help="Twitter screen names to follow")
    p.add_argument(
        "--file", "-f", default=None, help="File with one screen name per line"
    )
    p.add_argument(
        "--delay",
        type=float,
        default=settings.delay_follow,
        help=f"Seconds between follows (default: {settings.delay_follow})",
    )

    # --- unfollow ---
    p = sub.add_parser("unfollow", help="Batch unfollow users")
    p.add_argument("users", nargs="*", help="Twitter screen names to unfollow")
    p.add_argument(
        "--file", "-f", default=None, help="File with one screen name per line"
    )
    p.add_argument(
        "--delay",
        type=float,
        default=settings.delay_follow,
        help=f"Seconds between unfollows (default: {settings.delay_follow})",
    )

    # --- analyze ---
    p = sub.add_parser("analyze", help="Analyse tweets from a JSON file with AI")
    p.add_argument("input", help="Input tweets JSON file")
    p.add_argument(
        "--output", "-o", default=None, help="Save analysis results to JSON file"
    )
    p.add_argument(
        "--batch-size", type=int, default=10, help="Tweets per AI batch (default: 10)"
    )

    # --- add-to-list ---
    p = sub.add_parser("add-to-list", help="Add users to a Twitter list")
    p.add_argument("list_id", help="Target list ID (use 'lists' command to find)")
    p.add_argument("users", nargs="*", help="Twitter screen names to add")
    p.add_argument(
        "--file", "-f", default=None, help="File with one screen name per line"
    )
    p.add_argument(
        "--delay",
        type=float,
        default=settings.delay_list,
        help=f"Seconds between operations (default: {settings.delay_list})",
    )

    # --- search ---
    p = sub.add_parser(
        "search",
        aliases=["discover"],
        help="Search for tweets by topic or custom query",
    )
    p.add_argument(
        "--topic",
        choices=["ai", "crypto", "finance", "invest", "all"],
        default=None,
        help="Topic preset (default: all). Ignored if --query is provided.",
    )
    p.add_argument(
        "--query",
        "-q",
        default=None,
        help="Custom search query (overrides --topic). e.g. '\"Tesla\" OR $TSLA'",
    )
    p.add_argument(
        "--since", type=_parse_date, default=None, help="Start date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--until", type=_parse_date, default=None, help="End date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--limit", type=int, default=50, help="Max tweets to fetch (default: 50)"
    )
    p.add_argument("--output", "-o", default=None, help="Save tweets to JSON file")
    p.add_argument(
        "--sort",
        choices=["top", "latest"],
        default="top",
        help="Sort order: top (by engagement) or latest (by time). Default: top",
    )
    p.add_argument(
        "--min-faves",
        type=int,
        default=10,
        help="Minimum likes to filter noise (default: 10, 0 to disable)",
    )

    # --- evaluate ---
    p = sub.add_parser(
        "evaluate", help="Evaluate KOL quality via AI analysis of recent tweets"
    )
    p.add_argument("user", help="Twitter screen name to evaluate")
    p.add_argument(
        "--count",
        type=int,
        default=20,
        help="Number of recent tweets to fetch (default: 20)",
    )
    p.add_argument("--output", "-o", default=None, help="Save evaluation to JSON file")

    # --- followings ---
    p = sub.add_parser("followings", help="Show who a KOL is following")
    p.add_argument("user", help="Twitter screen name to look up")
    p.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Max users to fetch (default: 200)",
    )
    p.add_argument("--output", "-o", default=None, help="Save followings to JSON file")

    # --- trending ---
    p = sub.add_parser("trending", help="Show trending topics on Twitter")
    p.add_argument(
        "--category",
        choices=["trending", "news", "sports", "entertainment"],
        default="trending",
        help="Category filter (default: trending = all domains combined)",
    )
    p.add_argument(
        "--count",
        type=int,
        default=20,
        help="Number of trends to fetch (default: 20)",
    )
    p.add_argument("--output", "-o", default=None, help="Save trends to JSON file")

    # --- monitor ---
    p = sub.add_parser(
        "monitor", help="Periodically check trending + search + timeline + lists"
    )
    p.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Seconds between checks (default: 300 = 5 min)",
    )
    p.add_argument(
        "--topics",
        default=None,
        help="Comma-separated topic presets to search (default: all presets). e.g. 'ai,crypto,finance'",
    )
    p.add_argument(
        "--lists",
        default=None,
        help="Comma-separated list IDs to monitor. e.g. '12345,67890'",
    )
    p.add_argument(
        "--no-timeline",
        action="store_true",
        help="Skip home timeline check",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Max tweets per source per round (default: 30)",
    )
    p.add_argument(
        "--min-faves",
        type=int,
        default=10,
        help="Minimum likes for search results (default: 10)",
    )
    p.add_argument(
        "--output-dir",
        default=None,
        help="Directory to save each round's results as JSON",
    )

    # --- scan-followings-hl ---
    p = sub.add_parser(
        "scan-followings-hl",
        help="Scan followings of seed accounts to find HyperLiquid-related accounts",
    )
    p.add_argument(
        "--file",
        "-f",
        required=True,
        help="File with seed account handles",
    )
    p.add_argument(
        "--max-followings",
        type=int,
        default=200,
        help="Max followings to fetch per account (default: 200)",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="Seconds between accounts (default: 3)",
    )
    p.add_argument(
        "--output",
        "-o",
        default=None,
        help="Output report path (default: input file name + _hl_followings.md)",
    )

    # --- check-hyper-kol ---
    p = sub.add_parser(
        "check-hyper-kol",
        help="Check HyperLiquid relevance for a list of KOL accounts",
    )
    p.add_argument(
        "--file",
        "-f",
        required=True,
        help="File with KOL handles (one per line, or pipe-delimited)",
    )
    p.add_argument(
        "--count",
        type=int,
        default=20,
        help="Tweets to check per account (default: 20)",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=5.0,
        help="Seconds between accounts to avoid rate-limiting (default: 5)",
    )
    p.add_argument(
        "--output",
        "-o",
        default=None,
        help="Output report path (default: input file name + _hl_scored.md)",
    )

    # --- hotspot ---
    p = sub.add_parser(
        "hotspot",
        help="Aggregate tweets from multiple sources and identify hot events with AI",
    )
    p.add_argument(
        "--input",
        "-i",
        nargs="+",
        default=None,
        help="JSON files to analyze (skip live fetch). e.g. -i data/ai.json data/timeline.json",
    )
    p.add_argument(
        "--topics",
        default=None,
        help="Comma-separated topic presets for live fetch (default: all). e.g. 'ai,crypto,finance'",
    )
    p.add_argument(
        "--lists",
        default=None,
        help="Comma-separated list IDs for live fetch. e.g. '12345,67890'",
    )
    p.add_argument(
        "--no-timeline",
        action="store_true",
        help="Skip home timeline in live fetch",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Max tweets per source in live fetch (default: 50)",
    )
    p.add_argument(
        "--min-faves",
        type=int,
        default=10,
        help="Minimum likes for search results (default: 10)",
    )
    p.add_argument(
        "--output", "-o", default=None, help="Save hotspot analysis to JSON file"
    )

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

COMMAND_MAP = {
    "setup-cookies": cmd_setup_cookies,
    "login": cmd_login,
    "lists": cmd_lists,
    "list-tweets": cmd_list_tweets,
    "timeline": cmd_timeline,
    "follow": cmd_follow,
    "unfollow": cmd_unfollow,
    "add-to-list": cmd_add_to_list,
    "analyze": cmd_analyze,
    "search": cmd_discover,
    "discover": cmd_discover,
    "evaluate": cmd_evaluate,
    "followings": cmd_followings,
    "trending": cmd_trending,
    "monitor": cmd_monitor,
    "scan-followings-hl": cmd_scan_followings_hl,
    "check-hyper-kol": cmd_check_hyper_kol,
    "hotspot": cmd_hotspot,
}


def cli_main() -> None:
    setup_logging()

    parser = build_parser()
    args = parser.parse_args()

    handler = COMMAND_MAP.get(args.command)
    if handler is None:
        parser.print_help()
        sys.exit(1)

    asyncio.run(handler(args))


if __name__ == "__main__":
    cli_main()
