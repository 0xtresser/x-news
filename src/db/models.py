"""SQLAlchemy ORM models for x-news persistent storage."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Association table: event <-> tweet (many-to-many)
# ---------------------------------------------------------------------------

event_tweets = Table(
    "event_tweets",
    Base.metadata,
    Column(
        "event_id",
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tweet_id",
        String,
        ForeignKey("tweets.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


# ---------------------------------------------------------------------------
# Scan runs — one row per scheduled scan cycle
# ---------------------------------------------------------------------------


class ScanRun(Base):
    __tablename__ = "scan_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    completed_at = Column(DateTime, nullable=True)
    scan_type = Column(
        String(32), nullable=False
    )  # full | trending | discover | timeline | list
    source_detail = Column(String(128), nullable=True)  # e.g. topic name, list id
    tweets_found = Column(Integer, default=0)
    events_identified = Column(Integer, default=0)
    status = Column(
        String(16), nullable=False, default="running"
    )  # running | completed | failed
    error_message = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=True)

    # Relationships
    tweet_analyses = relationship("TweetAnalysis", back_populates="scan_run")
    events = relationship("Event", back_populates="scan_run")


# ---------------------------------------------------------------------------
# Tweets — deduplicated by Twitter ID
# ---------------------------------------------------------------------------


class Tweet(Base):
    __tablename__ = "tweets"

    id = Column(String, primary_key=True)  # Twitter tweet ID
    source = Column(String(32), nullable=False)  # discover | timeline | list | trending
    author = Column(String(64), nullable=False, index=True)
    author_id = Column(String(32), nullable=True)
    author_name = Column(String(128), nullable=True)
    text = Column(Text, nullable=False)
    text_zh = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=True, index=True)
    likes = Column(Integer, default=0)
    retweets = Column(Integer, default=0)
    replies = Column(Integer, default=0)
    views = Column(Integer, default=0)
    quote_count = Column(Integer, default=0)
    bookmark_count = Column(Integer, default=0)
    is_retweet = Column(Boolean, default=False)
    is_quote = Column(Boolean, default=False)
    url = Column(String(256), nullable=True)
    first_seen_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    last_seen_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    seen_count = Column(Integer, default=1)  # how many scan cycles picked this up

    # Relationships
    analyses = relationship(
        "TweetAnalysis", back_populates="tweet", cascade="all, delete-orphan"
    )
    events = relationship("Event", secondary=event_tweets, back_populates="tweets")

    __table_args__ = (
        Index("ix_tweets_created_at_source", "created_at", "source"),
        Index("ix_tweets_author_created", "author", "created_at"),
        Index("ix_tweets_first_seen_at", "first_seen_at"),
    )


# ---------------------------------------------------------------------------
# Tweet metric snapshots — one row per scan observation
# ---------------------------------------------------------------------------


class TweetMetricSnapshot(Base):
    __tablename__ = "tweet_metric_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tweet_id = Column(
        String, ForeignKey("tweets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scan_run_id = Column(
        Integer, ForeignKey("scan_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source = Column(String(128), nullable=False, default="")
    source_detail = Column(String(256), nullable=True)
    likes = Column(Integer, default=0)
    retweets = Column(Integer, default=0)
    replies = Column(Integer, default=0)
    views = Column(Integer, default=0)
    quote_count = Column(Integer, default=0)
    bookmark_count = Column(Integer, default=0)
    observed_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    tweet = relationship("Tweet")
    scan_run = relationship("ScanRun")

    __table_args__ = (
        Index("ix_metric_snapshots_observed", "observed_at"),
        Index("ix_metric_snapshots_source_observed", "source", "observed_at"),
        Index("ix_metric_snapshots_scan_tweet", "scan_run_id", "tweet_id"),
    )


# ---------------------------------------------------------------------------
# Tweet analyses — AI scoring results
# ---------------------------------------------------------------------------


class TweetAnalysis(Base):
    __tablename__ = "tweet_analyses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tweet_id = Column(
        String, ForeignKey("tweets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scan_run_id = Column(
        Integer, ForeignKey("scan_runs.id", ondelete="SET NULL"), nullable=True
    )
    category = Column(
        String(32), nullable=True
    )  # investment_opportunity | tech_insight | industry_news | noise
    importance = Column(Float, default=0.0)
    info_value = Column(Float, default=0.0)
    invest_value = Column(Float, default=0.0)
    summary = Column(Text, nullable=True)
    summary_en = Column(Text, nullable=True)
    reasoning = Column(Text, nullable=True)
    reasoning_en = Column(Text, nullable=True)
    analyzed_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    tweet = relationship("Tweet", back_populates="analyses")
    scan_run = relationship("ScanRun", back_populates="tweet_analyses")

    __table_args__ = (
        Index("ix_analysis_importance", "importance"),
        Index("ix_analysis_info_value", "info_value"),
        Index("ix_analysis_invest_value", "invest_value"),
        Index("ix_analysis_analyzed_at", "analyzed_at"),
    )


# ---------------------------------------------------------------------------
# Events — hotspot clusters (aggregated from tweets by AI)
# ---------------------------------------------------------------------------


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_name = Column(String(256), nullable=False)
    event_name_en = Column(String(256), nullable=True)
    domain = Column(
        String(32), nullable=True
    )  # crypto | web3 | finance | investment | tech | politics | other
    base_hotness = Column(Float, default=0.0)  # raw AI score
    effective_hotness = Column(Float, default=0.0)  # after decay
    invest_relevance = Column(Float, default=0.0)
    summary = Column(Text, nullable=True)
    summary_en = Column(Text, nullable=True)
    action_hint = Column(String(256), nullable=True)
    action_hint_en = Column(String(256), nullable=True)
    first_seen_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    last_updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    scan_run_id = Column(
        Integer, ForeignKey("scan_runs.id", ondelete="SET NULL"), nullable=True
    )
    is_active = Column(Boolean, default=True)  # False = decayed below threshold

    # Relationships
    tweets = relationship("Tweet", secondary=event_tweets, back_populates="events")
    scan_run = relationship("ScanRun", back_populates="events")
    kol_mentions = relationship(
        "KolProfile", back_populates="event", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_events_effective_hotness", "effective_hotness"),
        Index("ix_events_domain", "domain"),
        Index("ix_events_first_seen", "first_seen_at"),
        Index("ix_events_active_hotness", "is_active", "effective_hotness"),
    )


# ---------------------------------------------------------------------------
# KOL profiles — evaluation results (per-event or standalone)
# ---------------------------------------------------------------------------


class KolProfile(Base):
    __tablename__ = "kol_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    screen_name = Column(String(64), nullable=False, index=True)
    event_id = Column(
        Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True
    )
    overall_score = Column(Float, default=0.0)
    consistency_score = Column(Float, default=0.0)
    depth_score = Column(Float, default=0.0)
    signal_noise_ratio = Column(String(16), nullable=True)  # e.g. "30%"
    primary_topics = Column(Text, nullable=True)  # JSON array as string
    recommendation = Column(
        String(32), nullable=True
    )  # worth_following | maybe | not_worth
    reasoning = Column(Text, nullable=True)
    reasoning_en = Column(Text, nullable=True)
    tweet_count_analyzed = Column(Integer, default=0)
    evaluated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    scan_run_id = Column(
        Integer, ForeignKey("scan_runs.id", ondelete="SET NULL"), nullable=True
    )

    # Relationships
    event = relationship("Event", back_populates="kol_mentions")

    __table_args__ = (
        Index("ix_kol_overall_score", "overall_score"),
        Index("ix_kol_evaluated_at", "evaluated_at"),
    )


# ---------------------------------------------------------------------------
# Tweet drafts — AI-generated Chinese tweet drafts from hot events
# ---------------------------------------------------------------------------


class TweetDraft(Base):
    __tablename__ = "tweet_drafts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(
        Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True
    )
    event_name = Column(String(256), nullable=False)
    title = Column(String(256), nullable=False)
    title_en = Column(String(256), nullable=True)
    content = Column(Text, nullable=False)  # the generated Chinese tweet
    content_en = Column(Text, nullable=True)
    source_summary = Column(Text, nullable=True)  # event summary used as source
    source_summary_en = Column(Text, nullable=True)
    source_tweets = Column(Text, nullable=True)  # JSON array of tweet snippets
    generated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    llm_model = Column(String(64), nullable=True)
    # Publish tracking — set after a successful POST /api/drafts/{id}/publish
    published_at = Column(DateTime, nullable=True)
    published_tweet_id = Column(String(64), nullable=True)
    published_url = Column(String(256), nullable=True)
    edited_at = Column(DateTime, nullable=True)

    # Relationships
    event = relationship("Event")

    __table_args__ = (Index("ix_drafts_generated_at", "generated_at"),)


# ---------------------------------------------------------------------------
# Topics — user-defined topic filters for cross-tab filtering
# ---------------------------------------------------------------------------


class Topic(Base):
    __tablename__ = "topics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False, unique=True)
    keywords = Column(Text, nullable=False)  # JSON array of search terms
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# ---------------------------------------------------------------------------
# Push history — Bark notification dedup (one row per (subject, level))
# ---------------------------------------------------------------------------


class PushHistory(Base):
    __tablename__ = "push_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_type = Column(String(16), nullable=False)  # "tweet" | "event"
    subject_id = Column(String(64), nullable=False, index=True)
    level = Column(Integer, nullable=False)  # 1=active popup, 2=passive
    score_at_push = Column(Float, nullable=False)
    pushed_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True
    )

    __table_args__ = (
        Index(
            "ix_push_subject_level",
            "subject_type",
            "subject_id",
            "level",
            unique=True,
        ),
    )


# ---------------------------------------------------------------------------
# App settings — single-row key/value store (e.g. UI lang preference)
# ---------------------------------------------------------------------------


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=True)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# Service probes — health-check results for twikit / openai / bark / lark
# ---------------------------------------------------------------------------


class ServiceProbe(Base):
    __tablename__ = "service_probes"

    service = Column(String(32), primary_key=True)  # twikit | openai | bark | lark
    status = Column(String(16), nullable=False)  # ok | degraded | down | disabled
    latency_ms = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)
    checked_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
