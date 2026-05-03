"""API routes for topic management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.db.engine import get_db
from src.db import crud
from src.api.schemas import EventInfo, TopicCreate, TopicInfo, TopicsResponse

router = APIRouter(prefix="/topics", tags=["topics"])


class TopicUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    keywords: list[str] | None = None


class TopicMatchesResponse(BaseModel):
    topic_id: int
    keywords: list[str]
    items: list[EventInfo]
    total: int


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=TopicsResponse)
def list_topics(db: Session = Depends(_db_session)):
    crud.ensure_default_topics(db)
    items = crud.list_topics(db)
    return TopicsResponse(items=items)


@router.post("", response_model=TopicInfo, status_code=201)
def create_topic(body: TopicCreate, db: Session = Depends(_db_session)):
    try:
        topic = crud.create_topic(db, name=body.name, keywords=body.keywords)
    except Exception:
        raise HTTPException(status_code=409, detail="Topic already exists")

    import json

    kw: list[str] = []
    if topic.keywords:
        try:
            kw = json.loads(topic.keywords)
        except (json.JSONDecodeError, TypeError):
            kw = [str(topic.keywords)]

    return TopicInfo(
        id=topic.id,
        name=topic.name,
        keywords=kw,
        created_at=topic.created_at.isoformat() if topic.created_at else None,
    )


@router.delete("/{topic_id}", status_code=204)
def delete_topic(topic_id: int, db: Session = Depends(_db_session)):
    if not crud.delete_topic(db, topic_id):
        raise HTTPException(status_code=404, detail="Topic not found")


@router.put("/{topic_id}", response_model=TopicInfo)
def update_topic(
    topic_id: int,
    payload: TopicUpdatePayload,
    db: Session = Depends(_db_session),
) -> TopicInfo:
    topic = crud.update_topic(db, topic_id, name=payload.name, keywords=payload.keywords)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    import json

    kw: list[str] = []
    if topic.keywords:
        try:
            kw = json.loads(topic.keywords)
        except (json.JSONDecodeError, TypeError):
            kw = [str(topic.keywords)]
    return TopicInfo(
        id=topic.id,
        name=topic.name,
        keywords=kw,
        created_at=topic.created_at.isoformat() if topic.created_at else None,
    )


@router.get("/{topic_id}/matches", response_model=TopicMatchesResponse)
def topic_matches(
    topic_id: int,
    hours: int = Query(48, ge=1, le=720),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(_db_session),
) -> TopicMatchesResponse:
    """Recent events whose name/summary matches this topic's keywords.

    Used by the Topics page to preview what hits each filter has produced.
    """
    topic = next((t for t in crud.list_topics(db) if t["id"] == topic_id), None)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    items, total = crud.query_events(
        db,
        hours=hours,
        topic_id=topic_id,
        active_only=False,
        limit=limit,
        offset=0,
    )
    return TopicMatchesResponse(
        topic_id=topic_id,
        keywords=topic["keywords"],
        items=[EventInfo(**i) for i in items],
        total=total,
    )
