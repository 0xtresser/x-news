"""FastAPI application — serves REST API and React static files."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from twikit import Client

from src.config import settings, log, setup_logging
from src.db import crud
from src.db.engine import get_db, init_db
from src.api.routes import (
    batch_ops,
    cookies,
    drafts,
    events,
    health,
    kols,
    notifications,
    runtime_settings,
    scan_runs,
    settings as settings_route,
    stats,
    topics,
    tweets,
    twitter_lists,
)

_twitter_client: Client | None = None


class LatestHashedAssetStaticFiles(StaticFiles):
    """Serve current Vite index assets when a browser requests a stale hash."""

    def __init__(self, *, directory: str):
        super().__init__(directory=directory)
        self._asset_dir = Path(directory)

    def _latest_index_asset(self, suffix: str) -> Path | None:
        candidates = sorted(
            self._asset_dir.glob(f"index-*.{suffix}"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return candidates[0] if candidates else None

    async def get_response(self, path: str, scope: Scope):
        try:
            return await super().get_response(path, scope)
        except Exception:
            if path.startswith("index-") and path.endswith((".js", ".css")):
                suffix = path.rsplit(".", 1)[-1]
                latest = self._latest_index_asset(suffix)
                if latest is not None:
                    from fastapi.responses import FileResponse

                    return FileResponse(latest)
            raise


def _get_twitter_client() -> Client | None:
    return _twitter_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown."""
    setup_logging()
    log.info("[api] Initializing database...")
    init_db()

    db = None
    try:
        db = get_db()
        removed = crud.cleanup_expired_data(db, settings.data_retention_days)
        log.info(
            "[api] Retention cleanup complete — "
            f"tweets={removed['tweets']}, analyses={removed['tweet_analyses']}, "
            f"events={removed['events']}, kols={removed['kols']}, scan_runs={removed['scan_runs']}"
        )
    finally:
        if db is not None:
            db.close()

    # Start scheduler if enabled
    if settings.enable_scheduler:
        from src.scheduler import start_scheduler, set_twitter_client
        from src.auth import create_client

        log.info("[api] Starting scheduler...")
        try:
            global _twitter_client
            client = await create_client()
            _twitter_client = client
            set_twitter_client(client)
            start_scheduler()
        except Exception as e:
            log.error(f"[api] Failed to start scheduler: {e}")
            log.warning("[api] Running in API-only mode (no auto-scanning)")

    log.info(f"[api] Server ready on port {settings.web_port}")
    yield

    # Shutdown
    if settings.enable_scheduler:
        from src.scheduler import stop_scheduler

        stop_scheduler()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="X-News Monitor",
        description="Twitter/X hotspot monitoring and AI analysis platform",
        version="0.3.0",
        lifespan=lifespan,
    )

    # CORS — allow React dev server
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Tighten in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API routes
    app.include_router(events.router, prefix="/api")
    app.include_router(tweets.router, prefix="/api")
    app.include_router(kols.router, prefix="/api")
    app.include_router(stats.router, prefix="/api")
    app.include_router(drafts.router, prefix="/api")
    app.include_router(topics.router, prefix="/api")
    app.include_router(scan_runs.router, prefix="/api")
    app.include_router(settings_route.router, prefix="/api")
    app.include_router(runtime_settings.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(cookies.router, prefix="/api")
    app.include_router(notifications.router, prefix="/api")
    app.include_router(twitter_lists.router, prefix="/api")
    app.include_router(batch_ops.router, prefix="/api")

    # Serve React SPA — static assets first, then fallback to index.html
    web_dist = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
    if web_dist.exists():
        from fastapi.responses import FileResponse

        # Mount static assets (js, css, images, etc.)
        app.mount(
            "/assets",
            LatestHashedAssetStaticFiles(directory=str(web_dist / "assets")),
            name="assets",
        )

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            """Serve static files or fall back to index.html for SPA routes."""
            file_path = web_dist / full_path
            if full_path and file_path.exists() and file_path.is_file():
                return FileResponse(file_path)
            return FileResponse(
                web_dist / "index.html",
                headers={"Cache-Control": "no-store"},
            )

    return app


app = create_app()
