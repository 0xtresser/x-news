"""Analyze tweets using an OpenAI-compatible LLM to identify valuable information."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from openai import AsyncOpenAI

from src.config import settings, log


# ---------------------------------------------------------------------------
# JSON repair utility (keep exactly as-is — well tested)
# ---------------------------------------------------------------------------


def _repair_truncated_json(text: str) -> str | None:
    """Attempt to repair truncated JSON arrays from LLM output.

    Common failure: LLM cuts off mid-string in a large JSON array.
    Strategy: find the last complete object in the array and close it.
    """
    text = text.strip()

    # Try parsing as-is first
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # Find the last complete JSON object boundary (closing brace followed by optional comma)
    # and close the array there
    last_complete = -1
    brace_depth = 0
    in_string = False
    escape_next = False

    for idx, ch in enumerate(text):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\":
            escape_next = True
            continue
        if ch == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
            if brace_depth == 0:
                last_complete = idx

    if last_complete > 0:
        repaired = text[: last_complete + 1].rstrip(", \n\t") + "\n]"
        # Make sure it starts with [
        if not repaired.lstrip().startswith("["):
            repaired = "[" + repaired.lstrip()
        try:
            json.loads(repaired)
            return repaired
        except json.JSONDecodeError:
            pass

    return None


# ---------------------------------------------------------------------------
# Prompts — tweet batch analysis
# ---------------------------------------------------------------------------

ANALYSIS_SYSTEM_PROMPT = """\
你是一位资深市场分析师，专注于 AI、Web3 和加密货币领域。

你的任务是分析来自 KOL（关键意见领袖）的推文，判断其中是否包含有价值的信息。

将每条推文归入以下类别之一：
- investment_opportunity: 包含 alpha 信息 — 代币发行、融资轮次、早期信号、影响市场的事件
- tech_insight: 有意义的技术进展 — 新模型、协议升级、架构突破
- industry_news: 重要行业事件 — 合作、监管、收购、团队变动
- noise: 普通观点、喊单、meme、个人内容、低信息量推文

== 综合重要性评分 (importance) ==
从 1（无关紧要）到 10（关键/紧急）。
评分指南：
- 严格筛选。大多数推文都是 noise。只有真正有价值的才给 >= 6 分。
- 来自可靠来源的真实融资轮次或代币发行 = 7-9
- 模糊的“看好 AI”言论 = 2-3（noise）
- 知名研究者的详细技术分析 = 6-8
- 无证据的传闻 = 3-4
- 突发监管新闻 = 8-10

== 真实性与来源可信度门槛 ==
先判断新闻是否可能真实，再评分。疑似假新闻、钓鱼、仿冒官网、空投诈骗、未证实传闻，不应被当作新闻处理：
- 声称空投、claim、eligibility checker、输入钱包/Gas ID、连接钱包、代币领取，但链接不是项目官方域名或官方账号发布：归为 noise，importance/info_value/invest_value 最高 2 分，summary 为 null。
- 只有单个低互动/低阅读量账号发布，且没有官方账号、项目博客、交易所公告、主流媒体或多个独立可信来源交叉验证：归为 noise 或最高 3 分。
- 链接域名拼写异常、仿冒品牌、使用紧迫营销话术（LIVE、claim now、limited、proof of pain 等）：视为高风险诈骗，忽略。
- 对“空投已开放”“代币可领取”“资格查询器上线”这类消息，必须默认怀疑，除非文本明确来自官方账号/官方域名并有足够传播验证。

== 时效性衡减 (freshness) ==
每条推文都包含发布时间和距今多久。时效性是所有评分的核心修正因子：
- < 1 小时前：无衰减，按实际价值评分
- 1-6 小时前：轻微衰减，仍然有价值
- 6-24 小时前：明显衰减，除非是深度分析类（深度分析的价值不受时间影响）
- 1-3 天前：大幅衰减，除非是持续发酵的重大事件
- > 3 天前：几乎无价值，已被 market price in

重要：时效性衰减同时影响 importance、info_value、invest_value 三个评分。
一条 3 天前的财报新闻，即使内容本身重要，也应该获得较低的评分，因为它已经被 price in。

== 信息价值评分 (info_value) ==
从 1 到 10，评估推文的信息质量。关注两个子维度：
1. 深度：信息分析的深入程度，是否有独到见解、数据支撑、因果推理
2. 时效性：结合推文发布时间和当前时间的差距，越新鲜价值越高

信息价值示例：
- 最快报道伊朗进攻以色列的推文（10 分钟前发布） = 9（极高及时性）
- 同样的新闻，但已经是 2 天前的 = 3（过时）
- 最深度分析中东战争持续时间的推文 = 8（极高深度，深度分析不受时间衰减）
- 转发新闻链接不加分析 = 2-3

== 投资价值评分 (invest_value) ==
从 1 到 10，评估推文对投资决策的帮助。关注：
1. 是否直接影响或关联到具体资产（加密资产：BTC、ETH、各种代币；传统资产：黄金、原油、股票等）
2. 分析是否全面（多因素分析，而非单一观点）
3. 时效性：分析是否在资产 price in 之前做出（结合推文时间判断）

投资价值示例：
- 提前预测中东战争对黄金、BTC、原油价格影响（10 分钟前发布） = 9
- 同样的分析，但 2 天前发布，价格已反映 = 3（已 price in）
- 发现某代币即将上线主流交易所的一手信息 = 8-9
- 喊单“BTC to the moon”无分析 = 1-2
- 事后总结“昨天 BTC 跌了因为 XX” = 3-4（已 price in）

中文字段使用中文，带 _en 后缀的字段使用自然英文。
"""
ANALYSIS_USER_PROMPT = """\
分析以下推文。对每条推文，生成一个 JSON 对象，包含以下字段：
- tweet_id: 推文 ID
- category: 类别，取值为 [investment_opportunity, tech_insight, industry_news, noise] 之一
- importance: 综合重要性评分 1-10
- info_value: 信息价值评分 1-10（深度 + 及时性）
- invest_value: 投资价值评分 1-10（资产关联性 + 分析全面性 + 时效性）
- text_zh: 推文正文的中文翻译（简洁自然，保持原意；如果已经是中文则原样返回）
- summary: 用一句中文概括关键信息（如果重要的话），否则为 null
- summary_en: One-sentence English summary of the key information (or null if not important)
- reasoning: 用中文简要解释你的评分理由
- reasoning_en: Brief English reasoning for your scores

待分析的推文：
{tweets_block}

只返回一个 JSON 数组，不要包含 markdown 格式或 JSON 之外的任何文字。
"""


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _as_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


_AIRDROP_CLAIM_PATTERNS = (
    "airdrop",
    "claim",
    "eligibility",
    "checker",
    "eligible",
    "gas id",
    "gasid",
    "token is live",
    "airdrop is live",
    "空投",
    "领取",
    "申领",
    "资格查询",
    "钱包",
)
_SUSPICIOUS_LINK_MARKERS = (
    "fundation",
    "foundaton",
    "foundati0n",
    "airdrop",
    "claim",
    "eligibility",
    "checker",
)
_TRUSTED_LINK_HOSTS = (
    "x.com",
    "twitter.com",
    "github.com",
    "medium.com",
    "mirror.xyz",
)
_LOW_CREDIBILITY_REASON_ZH = (
    "疑似低可信空投/钓鱼信息：空投或资格查询叙事、外部链接、传播验证不足，按噪音处理。"
)
_LOW_CREDIBILITY_REASON_EN = (
    "Likely low-credibility airdrop/phishing claim: airdrop or eligibility-checker framing, external link, and insufficient distribution proof."
)


def _extract_urls(text: str) -> list[str]:
    return re.findall(r"https?://[^\s)>\]]+", text)


def _host_from_url(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _is_trusted_host(host: str) -> bool:
    return any(
        host == trusted or host.endswith(f".{trusted}")
        for trusted in _TRUSTED_LINK_HOSTS
    )


def is_low_credibility_airdrop_claim(tweet: dict[str, Any]) -> bool:
    """Conservative scam filter for low-reach airdrop/eligibility claims.

    This catches the common pattern where an account announces a token/airdrop
    checker with an external link before any credible distribution exists.
    """
    text = str(tweet.get("text") or "")
    folded = text.lower()
    if not any(pattern in folded for pattern in _AIRDROP_CLAIM_PATTERNS):
        return False

    urls = _extract_urls(text)
    external_hosts = [
        host
        for host in (_host_from_url(url) for url in urls)
        if host and not _is_trusted_host(host)
    ]
    if not external_hosts:
        return False

    if any(
        marker in host
        for host in external_hosts
        for marker in _SUSPICIOUS_LINK_MARKERS
    ):
        return True

    views = _as_int(tweet.get("views"))
    engagement = (
        _as_int(tweet.get("likes"))
        + _as_int(tweet.get("retweets"))
        + _as_int(tweet.get("replies"))
        + _as_int(tweet.get("quote_count"))
    )
    return (0 < views < 1000) or engagement < 10


def apply_low_credibility_guard(
    analyses: list[dict[str, Any]], tweets_by_id: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Downgrade likely scam/low-credibility airdrop claims before persistence."""
    guarded: list[dict[str, Any]] = []
    for analysis in analyses:
        tweet_id = str(analysis.get("tweet_id", ""))
        tweet = tweets_by_id.get(tweet_id)
        if not tweet or not is_low_credibility_airdrop_claim(tweet):
            guarded.append(analysis)
            continue

        updated = dict(analysis)
        updated["category"] = "noise"
        updated["importance"] = min(_as_float(updated.get("importance", 0)), 2.0)
        updated["info_value"] = min(_as_float(updated.get("info_value", 0)), 2.0)
        updated["invest_value"] = min(_as_float(updated.get("invest_value", 0)), 2.0)
        updated["summary"] = None
        updated["summary_en"] = None
        updated["reasoning"] = _LOW_CREDIBILITY_REASON_ZH
        updated["reasoning_en"] = _LOW_CREDIBILITY_REASON_EN
        guarded.append(updated)
    return guarded


def _format_tweet_for_analysis(tweet: dict[str, Any]) -> str:
    """Format a single tweet for the analysis prompt, including time-ago."""
    display_name = tweet.get("author_name") or tweet.get("author", "Unknown")
    screen_name = tweet.get("author", "unknown")
    engagement = (
        f"likes={tweet.get('likes', 0)}, "
        f"retweets={tweet.get('retweets', 0)}, "
        f"replies={tweet.get('replies', 0)}, "
        f"quotes={tweet.get('quote_count', 0)}, "
        f"bookmarks={tweet.get('bookmark_count', 0)}, "
        f"views={tweet.get('views', 0)}"
    )
    prefix = (
        "[RT] " if tweet.get("is_retweet") else "[QT] " if tweet.get("is_quote") else ""
    )

    # Calculate time ago
    age_label = ""
    created_at_str = tweet.get("created_at")
    if created_at_str:
        try:
            created_at = datetime.fromisoformat(created_at_str)
            now = datetime.now(timezone.utc)
            delta = now - created_at
            hours = delta.total_seconds() / 3600
            if hours < 1:
                age_label = f"{int(delta.total_seconds() / 60)} minutes ago"
            elif hours < 24:
                age_label = f"{hours:.1f} hours ago"
            elif hours < 72:
                age_label = f"{delta.days} days ago"
            else:
                age_label = f"{delta.days} days ago (过时)"
        except (ValueError, TypeError):
            pass

    time_line = f"Time: {created_at_str or '?'}"
    if age_label:
        time_line += f" ({age_label})"

    return (
        f"---\n"
        f"Tweet ID: {tweet['id']}\n"
        f"From: {display_name} (@{screen_name})\n"
        f"{time_line}\n"
        f"Engagement: {engagement}\n"
        f"Text: {prefix}{tweet['text']}\n"
    )


def _print_summary_table(
    results: list[dict[str, Any]], tweets_by_id: dict[str, dict[str, Any]]
) -> None:
    """Print a readable summary table of analysis results to the console."""
    if not results:
        print("\n  No analysis results.\n")
        return

    # Sort by importance descending
    sorted_results = sorted(
        results, key=lambda r: _as_float(r.get("importance", 0)), reverse=True
    )

    print()
    print(
        f"  {'Score':<6} {'Info':<5} {'Invest':<7} {'Category':<24} {'Author':<18} {'Summary'}"
    )
    print(f"  {'─' * 5}  {'─' * 4}  {'─' * 6}  {'─' * 23}  {'─' * 17}  {'─' * 36}")

    for r in sorted_results:
        score = _as_float(r.get("importance", 0))
        info = _as_float(r.get("info_value", 0))
        invest = _as_float(r.get("invest_value", 0))
        category = r.get("category", "?")
        tweet_id = str(r.get("tweet_id", ""))
        tweet = tweets_by_id.get(tweet_id, {})
        author = tweet.get("author", "?")
        summary = r.get("summary") or "—"
        if len(summary) > 50:
            summary = summary[:47] + "..."

        marker = (
            "!!!"
            if score >= 9
            else "!! "
            if score >= 7
            else "!  "
            if score >= 6
            else "   "
        )
        print(
            f"  {marker}{score:<3} {info:<5} {invest:<7} "
            f"{category:<24} @{author:<17} {summary}"
        )

    important = sum(1 for r in results if _as_float(r.get("importance", 0)) >= 6)
    high_info = sum(1 for r in results if _as_float(r.get("info_value", 0)) >= 6)
    high_invest = sum(1 for r in results if _as_float(r.get("invest_value", 0)) >= 6)
    print()
    print(
        f"  Total: {len(results)} tweets analyzed | "
        f"Important: {important} | High info: {high_info} | High invest: {high_invest}"
    )
    print()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def analyze_tweets_from_file(
    input_path: str,
    output_path: str | None = None,
    batch_size: int = 10,
) -> list[dict[str, Any]]:
    """Analyse tweets from a JSON file with LLM and optionally save results.

    Parameters
    ----------
    input_path : path to a tweets JSON file (``{"tweets": [...]}`` format)
    output_path : optional path to write analysis results JSON
    batch_size : tweets per LLM API call (default 10)

    Returns
    -------
    list of all analysis result dicts
    """
    if not settings.llm_api_key:
        log.warning("LLM_API_KEY not set — skipping AI analysis")
        return []

    # --- Load tweets ---
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    tweets: list[dict[str, Any]] = data.get("tweets", [])
    if not tweets:
        log.info("No tweets found in input file")
        return []

    log.info(
        f"Analyzing {len(tweets)} tweets with {settings.llm_model} ({settings.llm_provider})..."
    )

    # Build lookup for summary table
    tweets_by_id: dict[str, dict[str, Any]] = {str(t["id"]): t for t in tweets}

    # --- Call LLM in chunks ---
    all_results: list[dict[str, Any]] = []
    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)

    for i in range(0, len(tweets), batch_size):
        chunk = tweets[i : i + batch_size]
        tweets_block = "\n".join(_format_tweet_for_analysis(t) for t in chunk)
        chunk_num = i // batch_size + 1
        response_text = ""

        try:
            response = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": ANALYSIS_USER_PROMPT.format(
                            tweets_block=tweets_block
                        ),
                    },
                ],
                max_tokens=4096,
                temperature=0.3,
            )

            # Parse response — with repair fallback for truncated output
            content = response.choices[0].message.content if response.choices else None
            if not content:
                log.warning(f"  Chunk {chunk_num}: empty response from LLM — skipping")
                continue
            response_text = content.strip()

            # MiniMax-M2.5 is a reasoning model — strip <think>...</think> tags
            response_text = re.sub(
                r"<think>[\s\S]*?</think>", "", response_text
            ).strip()

            # Handle potential markdown wrapping
            if response_text.startswith("```"):
                response_text = response_text.split("\n", 1)[1]
                response_text = response_text.rsplit("```", 1)[0]
                response_text = response_text.strip()

            try:
                analyses = json.loads(response_text)
            except json.JSONDecodeError:
                repaired = _repair_truncated_json(response_text)
                if repaired:
                    analyses = json.loads(repaired)
                    log.warning(
                        f"  Chunk {chunk_num}: repaired truncated JSON "
                        f"({len(analyses)} objects recovered)"
                    )
                else:
                    raise

            all_results.extend(analyses)

            important_count = sum(
                1 for a in analyses if _as_float(a.get("importance", 0)) >= 6
            )
            log.info(
                f"  Chunk {chunk_num}: "
                f"{len(analyses)} analyzed, {important_count} important"
            )

        except json.JSONDecodeError as e:
            preview = response_text[:500] if response_text else "(empty)"
            log.error(f"Failed to parse LLM response for chunk {chunk_num}: {e}")
            log.debug(f"Raw response preview: {preview}")
        except Exception as e:
            log.error(f"LLM API error on chunk {chunk_num}: {e}")

    all_results = apply_low_credibility_guard(all_results, tweets_by_id)

    # --- Print summary ---
    _print_summary_table(all_results, tweets_by_id)

    # --- Save results ---
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
            "model": settings.llm_model,
            "source_file": str(input_path),
            "count": len(all_results),
            "results": all_results,
        }
        with open(out, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        log.info(f"Analysis results saved to {out}")

    log.info(
        f"Analysis complete: {len(tweets)} tweets processed, "
        f"{sum(1 for r in all_results if _as_float(r.get('importance', 0)) >= 6)} flagged important"
    )
    return all_results


# ---------------------------------------------------------------------------
# KOL evaluation
# ---------------------------------------------------------------------------

KOL_EVAL_SYSTEM_PROMPT = """\
你是一位资深的社交媒体分析师，专注于 AI、Web3 和加密货币领域。

你的任务是评估一个 Twitter KOL（关键意见领袖）是否值得关注。
只有那些持续发布有用信息、发布高价值信息的 KOL 才值得关注。
偶尔发一条有价值推文的 KOL 不值得关注——一致性和持续性是关键。

评估维度：
1. 内容一致性：是否持续发布高价值内容，还是偶尔为之
2. 专业深度：推文是深度分析还是浅层转发/喊单
3. 信噪比：有价值推文占总推文的比例
4. 领域专注：主要关注哪些领域（AI、加密货币、Web3、宏观经济等）
5. 信息时效性：推文发布是否及时，是否能在事件发生时第一时间提供信息
6. 投资参考价值：推文是否能帮助做出投资决策
7. 粉丝数与影响力：粉丝数量是影响力的参考指标，但不是决定因素。粉丝少但内容优质的 KOL 同样值得关注
8. 个人简介：profile 描述是否展示了专业背景、行业经验或机构背景

== 时效性感知 ==
每条推文都标注了发布时间和距今多久（如 "2.5 hours ago"、"3 days ago (过时)"）。
在评估 KOL 时，请特别关注：
- 该 KOL 是否能在事件发生的第一时间发布信息（对比推文时间和事件时间）
- 是否经常在事件已经过时后才发布（"事后诸葛亮"型 KOL 价值较低）
- 深度分析型 KOL 不受此规则影响——深度分析即使晚一些发布也有持久价值
- 在 reasoning 中明确提及该 KOL 的时效性表现

中文字段使用中文，带 _en 后缀的字段使用自然英文。
"""

KOL_EVAL_USER_PROMPT = """\
以下是 Twitter 用户 @{screen_name} 的信息。

== 用户资料 ==
粉丝数: {followers_count}
个人简介: {bio}

== 最近 {count} 条推文 ==
请综合用户资料和推文内容进行评估，返回一个 JSON 对象（不是数组），包含以下字段：

- screen_name: 用户名
- overall_score: 综合评分 1-10
- consistency_score: 内容一致性评分 1-10（持续输出高价值内容的程度）
- depth_score: 专业深度评分 1-10
- signal_noise_ratio: 信噪比评估，用百分比表示，例如 "30%" 表示 30% 的推文有价值
- primary_topics: 主要关注领域列表，例如 ["AI", "加密货币"]
- recommendation: 取值为 "worth_following"、"maybe" 或 "not_worth"
- reasoning: 用 2-3 句中文详细解释你的判断理由（需提及粉丝数和简介对判断的影响）
- reasoning_en: 2-3 sentences in natural English explaining the recommendation (mention follower count and bio if relevant)
- highlights: 列出 1-3 条最有价值的推文 ID（如果有的话）

推文列表：
{tweets_block}

只返回一个 JSON 对象，不要包含 markdown 格式或 JSON 之外的任何文字。
"""


def _print_kol_evaluation(evaluation: dict[str, Any]) -> None:
    """Print a formatted KOL evaluation report to the console."""
    print()
    print("  " + "━" * 60)
    sn = evaluation.get("screen_name", "?")
    overall = evaluation.get("overall_score", 0)
    rec = evaluation.get("recommendation", "?")

    rec_display = {
        "worth_following": "✅ 值得关注",
        "maybe": "⚠️  可以关注",
        "not_worth": "❌ 不值得关注",
    }.get(rec, rec)

    print(f"  KOL 评估报告: @{sn}")
    print("  " + "─" * 60)
    print(f"  综合评分:     {overall}/10")
    print(f"  内容一致性:   {evaluation.get('consistency_score', 0)}/10")
    print(f"  专业深度:     {evaluation.get('depth_score', 0)}/10")
    print(f"  信噪比:       {evaluation.get('signal_noise_ratio', '?')}")
    print(f"  主要领域:     {', '.join(evaluation.get('primary_topics', []))}")
    print(f"  建议:         {rec_display}")
    print("  " + "─" * 60)
    reasoning = evaluation.get("reasoning", "")
    print(f"  理由: {reasoning}")

    highlights = evaluation.get("highlights", [])
    if highlights:
        print(f"  亮点推文: {', '.join(str(h) for h in highlights)}")

    print("  " + "━" * 60)
    print()


async def evaluate_kol(
    tweets: list[dict[str, Any]],
    screen_name: str,
    output_path: str | None = None,
    followers_count: int = 0,
    bio: str = "",
) -> dict[str, Any] | None:
    """Evaluate a KOL's quality using AI analysis of their recent tweets.

    Parameters
    ----------
    tweets : list of tweet dicts (from fetch_user_tweets)
    screen_name : the KOL's Twitter handle
    output_path : optional path to write evaluation JSON

    Returns
    -------
    evaluation dict or None if failed
    """
    if not settings.llm_api_key:
        log.warning("LLM_API_KEY not set — skipping KOL evaluation")
        return None

    if not tweets:
        log.info(f"No tweets to evaluate for @{screen_name}")
        return None

    tweets_block = "\n".join(_format_tweet_for_analysis(t) for t in tweets)

    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)

    response_text = ""
    try:
        response = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": KOL_EVAL_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": KOL_EVAL_USER_PROMPT.format(
                        screen_name=screen_name,
                        count=len(tweets),
                        followers_count=f"{followers_count:,}"
                        if followers_count
                        else "未知",
                        bio=bio or "无简介",
                        tweets_block=tweets_block,
                    ),
                },
            ],
            max_tokens=4096,
            temperature=0.3,
        )

        content = response.choices[0].message.content if response.choices else None
        if not content:
            log.warning("Empty response from LLM for KOL evaluation")
            return None
        response_text = content.strip()

        # Strip <think> tags (MiniMax-M2.5 reasoning model)
        response_text = re.sub(r"<think>[\s\S]*?</think>", "", response_text).strip()

        # Strip markdown code block wrapper
        if response_text.startswith("```"):
            response_text = response_text.split("\n", 1)[1]
            response_text = response_text.rsplit("```", 1)[0]
            response_text = response_text.strip()

        evaluation = json.loads(response_text)

    except json.JSONDecodeError as e:
        log.error(f"Failed to parse KOL evaluation response: {e}")
        log.debug(
            f"Raw response: {response_text[:500] if response_text else '(empty)'}"
        )
        return None
    except Exception as e:
        log.error(f"LLM API error during KOL evaluation: {e}")
        return None

    # Ensure screen_name is set
    evaluation.setdefault("screen_name", screen_name)

    _print_kol_evaluation(evaluation)

    # Save results
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "model": settings.llm_model,
            "screen_name": screen_name,
            "tweet_count": len(tweets),
            "evaluation": evaluation,
        }
        with open(out, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        log.info(f"KOL evaluation saved to {out}")

    return evaluation


# ---------------------------------------------------------------------------
# Hotspot: Event clustering
# ---------------------------------------------------------------------------

HOTSPOT_SYSTEM_PROMPT = """\
你是一个新闻事件聚合分析师，擅长从大量推文中识别核心事件。

你的任务：从给定的推文中提取当前正在发生的主要事件/话题，将讨论同一事件的推文归类到一起。

输出一个 JSON 数组，每个元素代表一个事件：
- event_name: 事件名称（简短，中文）
- event_name_en: Short English event name (concise, headline-style)
- domain: 所属领域，取值 [crypto, web3, finance, investment, tech, politics, other]
- hotness: 热度分 1-10（基于讨论该事件的推文数量、互动总量、话题传播速度、事件时效性）
- invest_relevance: 投资相关度 1-10（该事件对投资决策的直接影响程度）
- summary: 事件摘要（2-3 句中文，概括事件核心信息 + 市场影响）
- summary_en: 2-3 sentence English summary covering the core info + market impact
- tweet_ids: 涉及该事件的推文 ID 列表
- action_hint: 给投资者的行动建议（简短中文，如"关注后续政策"、"可考虑建仓"、"纯噪音忽略"）
- action_hint_en: Short English actionable hint for investors

== 时效性衰减规则 ==
每条推文都标注了发布时间和距今多久（如 "2.5 hours ago"、"3 days ago (过时)"）。
时效性是 hotness 和 invest_relevance 的核心修正因子：
- 事件相关推文均在 1 小时内：热度不衰减
- 事件相关推文大多在 6-24 小时前：热度适当下调（除非事件仍在持续发酵）
- 事件相关推文大多在 1-3 天前：热度大幅下调，invest_relevance 也应降低（市场已 price in）
- 事件相关推文超过 3 天前：该事件几乎无投资价值，hotness 和 invest_relevance 都应很低
- 例外：持续数天的重大事件（如战争、监管政策）可保持较高热度，但 action_hint 需注明"已持续多天"

排序规则：按 hotness 降序排列。
合并规则：讨论同一底层事件的推文必须合并（如"BTC 暴跌"和"比特币跌破 6 万"是同一事件）。
过滤规则：纯个人观点、广告、meme 等噪音不要归入任何事件，直接忽略。
真实性规则：先判定来源可信度。疑似空投诈骗、仿冒链接、低阅读量账号发布的 claim/eligibility checker/连接钱包类消息，即使有互动也不要聚合成事件；只有官方账号/官方域名或多个独立可信来源验证后，才可作为事件。

中文字段使用中文，带 _en 后缀的字段使用自然英文。只返回 JSON 数组，不要包含 markdown 格式或 JSON 之外的任何文字。
"""

HOTSPOT_USER_PROMPT = """\
以下是从多个来源收集的 {count} 条推文。请识别其中的核心事件/话题，将相关推文归类聚合。

推文列表：
{tweets_block}

只返回 JSON 数组。
"""


async def aggregate_hotspots(
    tweets: list[dict[str, Any]],
    output_path: str | None = None,
    batch_size: int = 50,
) -> list[dict[str, Any]]:
    """Cluster tweets into events/hotspots using AI.

    Parameters
    ----------
    tweets : merged tweet list from multiple sources
    output_path : optional path to write hotspot results JSON
    batch_size : tweets per LLM call (default 50, larger for better clustering)

    Returns
    -------
    list of event dicts sorted by hotness
    """
    if not settings.llm_api_key:
        log.warning("LLM_API_KEY not set — skipping hotspot analysis")
        return []

    if not tweets:
        log.info("No tweets to cluster")
        return []

    # Deduplicate by tweet ID
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for t in tweets:
        tid = str(t.get("id", ""))
        if tid and tid not in seen:
            seen.add(tid)
            unique.append(t)
    tweets = [t for t in unique if not is_low_credibility_airdrop_claim(t)]
    if not tweets:
        log.info("All candidate hotspot tweets were filtered as low-credibility")
        return []

    log.info(
        f"Clustering {len(tweets)} tweets into hotspots with {settings.llm_model}..."
    )

    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    all_events: list[dict[str, Any]] = []

    def _parse_hotspot_response(response_text: str) -> list[dict[str, Any]]:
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
            raise ValueError("Hotspot response is not a JSON array")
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

    def _response_diagnostics(response: Any) -> str:
        if not getattr(response, "choices", None):
            return "no choices"

        choice = response.choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        usage = getattr(response, "usage", None)
        usage_text = ""
        if usage is not None:
            prompt_tokens = getattr(usage, "prompt_tokens", None)
            completion_tokens = getattr(usage, "completion_tokens", None)
            total_tokens = getattr(usage, "total_tokens", None)
            usage_text = (
                f", tokens prompt={prompt_tokens}, "
                f"completion={completion_tokens}, total={total_tokens}"
            )
        return f"finish_reason={finish_reason}{usage_text}"

    async def _request_chunk(
        chunk: list[dict[str, Any]],
        chunk_label: str,
    ) -> list[dict[str, Any]]:
        tweets_block = "\n".join(_format_tweet_for_analysis(t) for t in chunk)
        response = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": HOTSPOT_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": HOTSPOT_USER_PROMPT.format(
                        count=len(chunk),
                        tweets_block=tweets_block,
                    ),
                },
            ],
            max_tokens=8192,
            temperature=0.3,
        )

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise ValueError(
                f"empty response from LLM ({_response_diagnostics(response)})"
            )

        response_text = content.strip()
        events = _parse_hotspot_response(response_text)
        log.info(f"  Hotspot chunk {chunk_label}: {len(events)} events identified")
        return events

    async def _cluster_chunk_with_recovery(
        chunk: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        label = _chunk_label(chunk)
        try:
            return await _request_chunk(chunk, label)
        except Exception as e:
            log.warning(f"Hotspot clustering failed for chunk {label}: {e}")
            if len(chunk) <= 1:
                return []

            left, right = _split_chunk(chunk)
            log.warning(
                f"Retrying hotspot clustering by splitting chunk {label} into {len(left)} + {len(right)}"
            )
            recovered: list[dict[str, Any]] = []
            recovered.extend(await _cluster_chunk_with_recovery(left))
            if right:
                recovered.extend(await _cluster_chunk_with_recovery(right))
            return recovered

    for i in range(0, len(tweets), batch_size):
        chunk = tweets[i : i + batch_size]
        all_events.extend(await _cluster_chunk_with_recovery(chunk))

    # Merge duplicate events across chunks (same event_name → combine tweet_ids)
    merged: dict[str, dict[str, Any]] = {}
    for ev in all_events:
        name = ev.get("event_name", "未知事件")
        if name in merged:
            existing = merged[name]
            existing["tweet_ids"] = list(
                set(existing.get("tweet_ids", []) + ev.get("tweet_ids", []))
            )
            existing["hotness"] = max(
                _as_float(existing.get("hotness", 0)),
                _as_float(ev.get("hotness", 0)),
            )
        else:
            merged[name] = ev

    # Sort by hotness
    result = sorted(
        merged.values(), key=lambda e: _as_float(e.get("hotness", 0)), reverse=True
    )

    # Print summary
    _print_hotspot_table(result)

    # Save
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
            "model": settings.llm_model,
            "tweet_count": len(tweets),
            "event_count": len(result),
            "events": result,
        }
        with open(out, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        log.info(f"Hotspot analysis saved to {out}")

    return result


def _print_hotspot_table(events: list[dict[str, Any]]) -> None:
    """Print a ranked event summary table."""
    if not events:
        print("\n  No events identified.\n")
        return

    print()
    print(f"  {'#':<4} {'Hot':<4} {'Inv':<4} {'Domain':<12} {'Event':<30} Summary")
    print(f"  {'─' * 3}  {'─' * 3}  {'─' * 3}  {'─' * 11}  {'─' * 29}  {'─' * 40}")

    for i, ev in enumerate(events, 1):
        hotness = _as_float(ev.get("hotness", 0))
        invest = _as_float(ev.get("invest_relevance", 0))
        domain = ev.get("domain", "?")
        name = ev.get("event_name", "?")
        if len(name) > 29:
            name = name[:26] + "..."
        summary = ev.get("summary", "")
        if len(summary) > 50:
            summary = summary[:47] + "..."
        tweet_count = len(ev.get("tweet_ids", []))
        action = ev.get("action_hint", "")

        fire = "🔥" if hotness >= 8 else "⚡" if hotness >= 5 else "  "
        print(
            f"  {fire}{i:<3} {hotness:<4} {invest:<4} {domain:<12} {name:<30} {summary}"
        )
        if action:
            print(f"       └─ 建议: {action}  ({tweet_count} tweets)")

    print(f"\n  共 {len(events)} 个事件\n")


# ---------------------------------------------------------------------------
# Tweet draft generation
# ---------------------------------------------------------------------------

TWEET_DRAFT_SYSTEM_PROMPT = """\
你是一位专注于 AI、Web3 和加密货币领域的双语推特博主，同时面向中文区与英文区读者。

你的任务是基于一个热点事件和相关推文，撰写两个版本的推文：一份中文，一份英文。读者可能还没有看到这个事件的讨论。

写作要求（中英文版本均适用）：
1. 中文版本用中文，英文版本用自然英文（不要逐字翻译，要写得像母语博主原创）
2. 总结事件的核心信息，不要逐条翻译原推文
3. 提炼关键事实和数据（如有），保证信息准确
4. 如果事件涉及投资机会或风险，简要提及
5. 篇幅不限，可以写长文（500-2000字 / similar length in English），把事件的来龙去脉讲清楚
6. 不要使用 hashtag，不要 @ 任何人
7. 不要说"据报道"、"有消息称" / "reportedly" 等模糊表述，直接陈述事实
8. 语气自信，像一个对行业有深度了解的内部人士
9. 中文与英文版本要传达同样的事实，但不必逐句对应——英文要符合英文 Twitter 习惯

输出格式：返回一个 JSON 对象：
{
  "title": "中文事件标题（10字以内）",
  "content": "中文推文正文",
  "title_en": "Short English headline (under 12 words)",
  "content_en": "English tweet body — natural, idiomatic English, same factual content"
}

只返回 JSON，不要包含 markdown 格式或其他文字。
"""

TWEET_DRAFT_USER_PROMPT = """\
热点事件：{event_name}
事件摘要：{event_summary}
所属领域：{domain}
热度评分：{hotness}/10
投资相关度：{invest_relevance}/10

相关推文（可能是英文的，请用中文总结）：
{tweets_block}

请基于以上信息，撰写一篇中文推文。
"""


async def generate_tweet_draft(
    event: dict[str, Any],
    tweets: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Generate a Chinese tweet draft based on a hot event and its related tweets.

    Returns dict with 'title' and 'content' keys, or None on failure.
    """
    if not settings.llm_api_key:
        log.warning("LLM_API_KEY not set — skipping tweet draft generation")
        return None

    # Format source tweets
    tweets_block = "\n".join(_format_tweet_for_analysis(t) for t in tweets[:15])

    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)

    response_text = ""
    try:
        response = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": TWEET_DRAFT_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": TWEET_DRAFT_USER_PROMPT.format(
                        event_name=event.get("event_name", "未知事件"),
                        event_summary=event.get("summary", "无摘要"),
                        domain=event.get("domain", "other"),
                        hotness=event.get("effective_hotness", 0),
                        invest_relevance=event.get("invest_relevance", 0),
                        tweets_block=tweets_block,
                    ),
                },
            ],
            max_tokens=4096,
            temperature=0.7,
        )

        content = response.choices[0].message.content if response.choices else None
        if not content:
            log.warning("Empty response from LLM for tweet draft")
            return None
        response_text = content.strip()

        # Strip <think> tags (MiniMax-M2.5 reasoning model)
        response_text = re.sub(r"<think>[\s\S]*?</think>", "", response_text).strip()

        # Strip markdown wrapper
        if response_text.startswith("```"):
            response_text = response_text.split("\n", 1)[1]
            response_text = response_text.rsplit("```", 1)[0]
            response_text = response_text.strip()

        result = json.loads(response_text)

        if not isinstance(result, dict) or "content" not in result:
            log.warning("Invalid tweet draft format from LLM")
            return None

        result.setdefault("title", event.get("event_name", "热点事件"))
        result.setdefault("title_en", event.get("event_name_en"))
        result.setdefault("content_en", None)
        log.info(f"Tweet draft generated: {result.get('title', '?')}")
        return result

    except json.JSONDecodeError as e:
        log.error(f"Failed to parse tweet draft response: {e}")
        log.debug(
            f"Raw response: {response_text[:500] if response_text else '(empty)'}"
        )
        return None
    except Exception as e:
        log.error(f"LLM API error during tweet draft generation: {e}")
        return None


TRANSLATE_REPLIES_SYSTEM_PROMPT = """\
你是一位中英文翻译专家。将推文评论翻译成简洁自然的中文。
保持原意，不要添加解释。如果原文已经是中文，直接返回原文。
"""


async def translate_texts(
    texts: list[str],
    *,
    item_label: str,
) -> list[str]:
    if not texts:
        return []
    if not settings.llm_api_key:
        return texts

    texts_block = "\n".join(f"[{i}] {text}" for i, text in enumerate(texts))
    user_prompt = (
        f"将以下 {len(texts)} 条{item_label}翻译成中文。\n"
        "返回 JSON 数组，每个元素是翻译后的中文字符串，顺序与输入一致。\n\n"
        f"{texts_block}"
    )

    client = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    try:
        response = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": TRANSLATE_REPLIES_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=4096,
            temperature=0.3,
        )
        content = response.choices[0].message.content if response.choices else None
        if not content:
            return texts

        content = content.strip()
        content = re.sub(r"<think>[\s\S]*?</think>", "", content).strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()

        translations = json.loads(content)
        if not isinstance(translations, list):
            return texts

        return [
            str(translations[i]) if i < len(translations) else text
            for i, text in enumerate(texts)
        ]
    except Exception as exc:
        log.warning(f"{item_label} translation failed: {exc}")
        return texts


async def translate_replies(
    replies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not replies:
        return []
    translations = await translate_texts(
        [r.get("text", "") for r in replies],
        item_label="推文评论",
    )
    for i, reply in enumerate(replies):
        reply["text_zh"] = (
            translations[i] if i < len(translations) else reply.get("text", "")
        )

    return replies
