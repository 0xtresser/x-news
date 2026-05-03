"""Bark test push + Lark preview/send manual triggers."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.config import settings, log
from src.db import crud
from src.db.engine import get_db


router = APIRouter(prefix="", tags=["notifications"])


def _db():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Bark test push (C.7)
# ---------------------------------------------------------------------------


class BarkTestRequest(BaseModel):
    title: str = "X-News test"
    body: str = "Manual test from Settings"


class BarkTestResponse(BaseModel):
    ok: bool
    detail: str | None = None


@router.post("/bark/test", response_model=BarkTestResponse)
async def bark_test(payload: BarkTestRequest | None = None) -> BarkTestResponse:
    if not settings.bark_key:
        raise HTTPException(status_code=400, detail="BARK_KEY not set")
    from src.bark_push import LEVEL_PASSIVE, push

    body_payload = payload or BarkTestRequest()
    ok = await push(
        level=LEVEL_PASSIVE,
        title=body_payload.title,
        body=body_payload.body,
        group="all",
    )
    return BarkTestResponse(ok=ok, detail=None if ok else "push failed (see backend log)")


# ---------------------------------------------------------------------------
# Lark preview + manual send (C.6)
# ---------------------------------------------------------------------------


class LarkPreviewLine(BaseModel):
    section: str  # header | events | tweets | kols | footer
    text: str
    href: str | None = None


class LarkPreviewResponse(BaseModel):
    title: str
    lines: list[LarkPreviewLine]
    period_label: str
    has_content: bool


def _flatten_post_content(post: dict) -> tuple[str, list[LarkPreviewLine]]:
    """Convert the nested Lark post payload into a flat list the UI can render."""
    body = post.get("post", {}).get("zh_cn", {})
    title = body.get("title", "")
    blocks = body.get("content", [])
    section = "header"
    lines: list[LarkPreviewLine] = []

    for paragraph in blocks:
        href: str | None = None
        text_chunks: list[str] = []
        for chunk in paragraph:
            tag = chunk.get("tag")
            if tag == "a":
                href = chunk.get("href")
                text_chunks.append(chunk.get("text", ""))
            else:
                text_chunks.append(chunk.get("text", ""))
        text = "".join(text_chunks).rstrip("\n")
        if not text:
            continue
        # Heuristic section tag based on heading markers in the existing builder
        if "🔥" in text:
            section = "events"
        elif "📰" in text:
            section = "tweets"
        elif "👤" in text:
            section = "kols"
        elif text.startswith("— "):
            section = "footer"
        lines.append(LarkPreviewLine(section=section, text=text, href=href))
    return title, lines


@router.get("/lark/preview", response_model=LarkPreviewResponse)
def lark_preview(db: Session = Depends(_db)) -> LarkPreviewResponse:
    from src.lark import _build_post_content

    events, _ = crud.query_events(db, hours=12, limit=8)
    tweets, _ = crud.query_tweets_analyzed(db, hours=12, min_importance=5, limit=5)
    kols, _ = crud.query_kols(db, hours=12, min_overall_score=5, limit=5)
    lang = crud.get_app_setting(db, "lang") or "zh"
    period_label = "12 hours" if lang == "en" else "12小时"

    post = _build_post_content(events, tweets, kols, period_label, lang=lang)
    title, lines = _flatten_post_content(post)
    return LarkPreviewResponse(
        title=title,
        lines=lines,
        period_label=period_label,
        has_content=bool(events or tweets),
    )


class LarkSendResponse(BaseModel):
    ok: bool
    detail: str | None = None
    sent_at: str | None = None


@router.post("/lark/send", response_model=LarkSendResponse)
async def lark_send(db: Session = Depends(_db)) -> LarkSendResponse:
    if not settings.lark_webhook_url:
        raise HTTPException(status_code=400, detail="LARK_WEBHOOK_URL not set")
    from src.lark import send_12h_summary

    try:
        ok = await send_12h_summary(db)
    except Exception as exc:
        log.warning(f"[lark] manual send failed: {exc}")
        return LarkSendResponse(ok=False, detail=str(exc)[:200])
    return LarkSendResponse(
        ok=bool(ok),
        sent_at=datetime.now(timezone.utc).isoformat() if ok else None,
        detail=None if ok else "no significant news in last 12h",
    )
