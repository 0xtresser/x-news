"""Pydantic schemas for API request/response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class PaginatedResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Any]


# ---------------------------------------------------------------------------
# Tweet schemas
# ---------------------------------------------------------------------------


class TweetInfo(BaseModel):
    id: str
    author: str
    author_name: str | None = None
    text: str
    text_zh: str = ""
    created_at: str | None = None
    likes: int = 0
    retweets: int = 0
    replies: int = 0
    views: int = 0
    quote_count: int = 0
    bookmark_count: int = 0
    url: str | None = None
    source: str = ""
    is_retweet: bool = False
    is_quote: bool = False


class AnalysisInfo(BaseModel):
    category: str | None = None
    importance: float = 0
    info_value: float = 0
    invest_value: float = 0
    summary: str | None = None
    summary_en: str | None = None
    reasoning: str | None = None
    reasoning_en: str | None = None
    analyzed_at: str | None = None


class TweetWithAnalysis(BaseModel):
    tweet: TweetInfo
    analysis: AnalysisInfo


class TweetsResponse(PaginatedResponse):
    items: list[TweetWithAnalysis]  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Event schemas
# ---------------------------------------------------------------------------


class EventInfo(BaseModel):
    id: int
    event_name: str
    event_name_en: str | None = None
    domain: str | None = None
    base_hotness: float = 0
    effective_hotness: float = 0
    invest_relevance: float = 0
    summary: str | None = None
    summary_en: str | None = None
    action_hint: str | None = None
    action_hint_en: str | None = None
    first_seen_at: str | None = None
    last_updated_at: str | None = None
    tweet_count: int = 0
    kol_authors: list[str] = Field(default_factory=list)
    total_likes: int = 0
    total_retweets: int = 0
    tweet_urls: list[str] = Field(default_factory=list)
    pushed_to_bark: bool = False
    bark_push_level: int | None = None
    bark_pushed_at: str | None = None
    bark_score_at_push: float | None = None


class EventsResponse(PaginatedResponse):
    items: list[EventInfo]  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# KOL schemas
# ---------------------------------------------------------------------------


class KolInfo(BaseModel):
    id: int
    screen_name: str
    overall_score: float = 0
    consistency_score: float = 0
    depth_score: float = 0
    signal_noise_ratio: str | None = None
    primary_topics: list[str] = Field(default_factory=list)
    recommendation: str | None = None
    reasoning: str | None = None
    reasoning_en: str | None = None
    tweet_count_analyzed: int = 0
    evaluated_at: str | None = None
    event_name: str | None = None


class KolsResponse(PaginatedResponse):
    items: list[KolInfo]  # type: ignore[assignment]


class TrendingKolInfo(BaseModel):
    id: int
    screen_name: str
    author_name: str | None = None
    trending_count: int = 0
    scan_count: int = 0
    tweet_count: int = 0
    max_views: int = 0
    last_seen_at: str | None = None


class TrendingKolsResponse(PaginatedResponse):
    items: list[TrendingKolInfo]  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


class ScanInfo(BaseModel):
    started_at: str | None = None
    status: str | None = None
    scan_type: str | None = None


class DashboardStats(BaseModel):
    tweets: dict[str, int]
    events: dict[str, int]
    kols: dict[str, int]
    analyses: dict[str, int]
    latest_scan: ScanInfo | None = None
    next_scan_at: str | None = None


# ---------------------------------------------------------------------------
# Tweet drafts
# ---------------------------------------------------------------------------


class TweetDraftInfo(BaseModel):
    id: int
    event_id: int | None = None
    event_name: str
    title: str
    title_en: str | None = None
    content: str
    content_en: str | None = None
    source_summary: str | None = None
    source_summary_en: str | None = None
    source_tweets: list[str] = Field(default_factory=list)
    generated_at: str | None = None
    llm_model: str | None = None
    edited_at: str | None = None
    published_at: str | None = None
    published_tweet_id: str | None = None
    published_url: str | None = None


class TweetDraftEditPayload(BaseModel):
    content: str = Field(..., min_length=1)
    title: str | None = None


class TweetDraftPublishResponse(BaseModel):
    ok: bool
    draft: TweetDraftInfo
    error: str | None = None


class TweetDraftsResponse(PaginatedResponse):
    items: list[TweetDraftInfo]  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# App settings
# ---------------------------------------------------------------------------


class AppSettings(BaseModel):
    lang: str = "zh"


# ---------------------------------------------------------------------------
# Topic schemas
# ---------------------------------------------------------------------------


class ReplyInfo(BaseModel):
    id: str
    author: str
    author_name: str | None = None
    text: str
    text_zh: str = ""
    likes: int = 0
    retweets: int = 0
    created_at: str | None = None


class TweetRepliesResponse(BaseModel):
    tweet_id: str
    replies: list[ReplyInfo] = Field(default_factory=list)


class TweetDetailForEvent(BaseModel):
    tweet: TweetInfo
    replies: list[ReplyInfo] = Field(default_factory=list)


class EventDetailResponse(BaseModel):
    event: EventInfo
    tweets: list[TweetDetailForEvent] = Field(default_factory=list)


class TopicCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    keywords: list[str] = Field(default_factory=list)


class TopicInfo(BaseModel):
    id: int
    name: str
    keywords: list[str] = Field(default_factory=list)
    created_at: str | None = None


class TopicsResponse(BaseModel):
    items: list[TopicInfo]


# ---------------------------------------------------------------------------
# Scan-run history (BY SCAN ROUND view)
# ---------------------------------------------------------------------------


class ScanRunSubInfo(BaseModel):
    id: int
    scan_type: str
    source_detail: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    status: str | None = None
    tweets_found: int = 0
    error_message: str | None = None
    metadata: dict[str, Any] | None = None


class ScanRunFullInfo(BaseModel):
    id: int
    started_at: str | None = None
    completed_at: str | None = None
    status: str | None = None
    tweets_found: int = 0
    events_identified: int = 0
    error_message: str | None = None
    sub_runs: list[ScanRunSubInfo] = Field(default_factory=list)


class ScanRunsResponse(BaseModel):
    items: list[ScanRunFullInfo]


class ScanTriggerResponse(BaseModel):
    status: str
    job_id: str | None = None


# ---------------------------------------------------------------------------
# Health / cookies / probes (frontend buckets A + B)
# ---------------------------------------------------------------------------


class ServiceProbeInfo(BaseModel):
    service: str
    status: str  # ok | degraded | down | disabled
    latency_ms: int | None = None
    error: str | None = None
    checked_at: str | None = None


class HealthProbesResponse(BaseModel):
    items: list[ServiceProbeInfo]


class ProxyStatus(BaseModel):
    configured: bool
    masked_url: str = ""
    egress_ip: str | None = None
    latency_ms: int | None = None
    error: str | None = None


class LlmStatus(BaseModel):
    provider: str = ""
    model: str = ""
    base_url: str = ""
    api_key_masked: str = ""
    last_call_status: str | None = None  # ok | error
    last_call_at: str | None = None
    last_error: str | None = None


class CookieStatus(BaseModel):
    cookie_path: str
    exists: bool
    has_required: bool
    cookie_count: int = 0
    auth_token_preview: str | None = None
    last_verified_at: str | None = None
    last_verified_status: str | None = None  # ok | error
    last_extracted_at: str | None = None
    extract_running: bool = False
    extract_supported: bool = True
    extract_error: str | None = None


class CookieActionResponse(BaseModel):
    status: str  # started | ok | error
    detail: str | None = None
    cookie: CookieStatus | None = None
