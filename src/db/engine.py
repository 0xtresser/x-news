"""Database engine and session management."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from src.config import log, settings
from src.db.models import Base

_engine = None
_SessionLocal = None


# Tables and the `_en` columns added in the bilingual i18n migration.
_BILINGUAL_MIGRATIONS: dict[str, tuple[str, ...]] = {
    "tweet_analyses": ("summary_en", "reasoning_en"),
    "events": ("event_name_en", "summary_en", "action_hint_en"),
    "kol_profiles": ("reasoning_en",),
    "tweet_drafts": ("title_en", "content_en", "source_summary_en"),
}

_TEXT_MIGRATIONS: dict[str, tuple[str, ...]] = {
    "scan_runs": ("metadata_json",),
}

_INTEGER_MIGRATIONS: dict[str, tuple[str, ...]] = {
    "tweets": ("quote_count", "bookmark_count"),
}

# Publish-tracking columns added on tweet_drafts for the C.2 frontend feature.
_DRAFT_PUBLISH_MIGRATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "tweet_drafts": (
        ("published_at", "DATETIME"),
        ("published_tweet_id", "TEXT"),
        ("published_url", "TEXT"),
        ("edited_at", "DATETIME"),
    ),
}


def _db_path() -> Path:
    """Resolve the SQLite database file path."""
    data_dir = settings.data_full_path
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "x_news.db"


def get_engine():
    """Get or create the SQLAlchemy engine (singleton)."""
    global _engine
    if _engine is None:
        db_url = f"sqlite:///{_db_path()}"
        _engine = create_engine(
            db_url,
            echo=False,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=30000;")
            cursor.close()

    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Get or create the session factory (singleton)."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal


def get_db() -> Session:
    """Create a new database session. Caller must close it."""
    factory = get_session_factory()
    return factory()


def _apply_bilingual_migrations(engine) -> None:
    """Add nullable `_en` columns onto existing SQLite tables when missing.

    `Base.metadata.create_all` does not alter existing tables, so we probe
    each table's columns via `PRAGMA table_info` and emit `ALTER TABLE ADD
    COLUMN` for every absent `_en` column. Idempotent across restarts.
    """
    with engine.begin() as conn:
        for table, columns in _BILINGUAL_MIGRATIONS.items():
            existing_rows = conn.execute(
                text(f"PRAGMA table_info({table})")
            ).fetchall()
            if not existing_rows:
                # Table not yet created — create_all will handle it with new columns.
                continue
            existing = {row[1] for row in existing_rows}
            for col in columns:
                if col in existing:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} TEXT"))
                log.info(f"[db] migration: added {table}.{col}")


def _apply_text_migrations(engine) -> None:
    """Add nullable text columns for older SQLite databases."""
    with engine.begin() as conn:
        for table, columns in _TEXT_MIGRATIONS.items():
            existing_rows = conn.execute(
                text(f"PRAGMA table_info({table})")
            ).fetchall()
            if not existing_rows:
                continue
            existing = {row[1] for row in existing_rows}
            for col in columns:
                if col in existing:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} TEXT"))
                log.info(f"[db] migration: added {table}.{col}")


def _apply_integer_migrations(engine) -> None:
    """Add nullable integer columns for older SQLite databases."""
    with engine.begin() as conn:
        for table, columns in _INTEGER_MIGRATIONS.items():
            existing_rows = conn.execute(
                text(f"PRAGMA table_info({table})")
            ).fetchall()
            if not existing_rows:
                continue
            existing = {row[1] for row in existing_rows}
            for col in columns:
                if col in existing:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER DEFAULT 0"))
                log.info(f"[db] migration: added {table}.{col}")


def _apply_typed_migrations(
    engine, plan: dict[str, tuple[tuple[str, str], ...]]
) -> None:
    """Generic ALTER TABLE ADD COLUMN runner for (column, sql_type) pairs."""
    with engine.begin() as conn:
        for table, columns in plan.items():
            existing_rows = conn.execute(
                text(f"PRAGMA table_info({table})")
            ).fetchall()
            if not existing_rows:
                continue
            existing = {row[1] for row in existing_rows}
            for col_name, col_type in columns:
                if col_name in existing:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))
                log.info(f"[db] migration: added {table}.{col_name}")


def init_db() -> None:
    """Create all tables if they don't exist, then run light migrations."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    _apply_bilingual_migrations(engine)
    _apply_text_migrations(engine)
    _apply_integer_migrations(engine)
    _apply_typed_migrations(engine, _DRAFT_PUBLISH_MIGRATIONS)
