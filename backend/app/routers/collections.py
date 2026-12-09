"""태그·단어장·출처·설정·메타 API."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Source, Tag, Wordbook, WordbookWord, WordSource, WordTag
from app.nlp.pos import POS_LABELS
from app.services import settings_store

router = APIRouter(prefix="/api", tags=["collections"])


# ───── 메타 ─────
@router.get("/health")
def health():
    from app.ai.service import ai_available
    from app.nlp import morph
    s = get_settings()
    enabled = ai_available()
    return {"status": "ok", "ai_enabled": enabled, "ai_model": s.gemini_model if enabled else None,
            "morph_available": morph.available(), "max_upload_mb": s.max_upload_mb}


@router.get("/meta/options")
def options():
    return {
        "pos": [{"value": k, "label": v} for k, v in POS_LABELS.items() if k],
        "jlpt": ["N5", "N4", "N3", "N2", "N1"],
        "statuses": [
            {"value": "unlearned", "label": "미학습"}, {"value": "started", "label": "학습 시작"},
            {"value": "learning", "label": "학습 중"}, {"value": "review_needed", "label": "복습 필요"},
            {"value": "mastered", "label": "암기 완료"},
        ],
    }


# ───── 태그 ─────
class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    color: str | None = Field(default=None, max_length=20)


@router.get("/tags")
def list_tags(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Tag, func.count(WordTag.word_id)).outerjoin(WordTag, WordTag.tag_id == Tag.id).group_by(Tag.id).order_by(Tag.name)
    ).all()
    return [{"id": t.id, "name": t.name, "color": t.color, "word_count": n} for t, n in rows]


@router.post("/tags", status_code=201)
def create_tag(body: TagIn, db: Session = Depends(get_db)):
    tag = Tag(name=body.name.strip(), color=body.color)
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="같은 이름의 태그가 이미 있습니다.")
    return {"id": tag.id, "name": tag.name, "color": tag.color, "word_count": 0}


@router.patch("/tags/{tag_id}")
def rename_tag(tag_id: int, body: TagIn, db: Session = Depends(get_db)):
    tag = db.get(Tag, tag_id)
    if not tag:
        raise HTTPException(404, detail="태그를 찾을 수 없습니다.")
    tag.name, tag.color = body.name.strip(), body.color
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="같은 이름의 태그가 이미 있습니다.")
    return {"id": tag.id, "name": tag.name, "color": tag.color}


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: int, db: Session = Depends(get_db)):
    tag = db.get(Tag, tag_id)
    if not tag:
        raise HTTPException(404, detail="태그를 찾을 수 없습니다.")
    db.delete(tag)
    db.commit()


# ───── 단어장 ─────
class WordbookIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)


@router.get("/wordbooks")
def list_wordbooks(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Wordbook, func.count(WordbookWord.word_id)).outerjoin(WordbookWord, WordbookWord.wordbook_id == Wordbook.id)
        .group_by(Wordbook.id).order_by(Wordbook.kind, Wordbook.name)
    ).all()
    return [{"id": b.id, "name": b.name, "description": b.description, "kind": b.kind, "song_id": b.song_id,
             "word_count": n} for b, n in rows]


@router.post("/wordbooks", status_code=201)
def create_wordbook(body: WordbookIn, db: Session = Depends(get_db)):
    wb = Wordbook(name=body.name.strip(), description=body.description)
    db.add(wb)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="같은 이름의 단어장이 이미 있습니다.")
    return {"id": wb.id, "name": wb.name, "description": wb.description, "kind": wb.kind, "song_id": None, "word_count": 0}


@router.patch("/wordbooks/{wb_id}")
def update_wordbook(wb_id: int, body: WordbookIn, db: Session = Depends(get_db)):
    wb = db.get(Wordbook, wb_id)
    if not wb:
        raise HTTPException(404, detail="단어장을 찾을 수 없습니다.")
    wb.name, wb.description = body.name.strip(), body.description
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="같은 이름의 단어장이 이미 있습니다.")
    return {"id": wb.id, "name": wb.name, "description": wb.description}


@router.delete("/wordbooks/{wb_id}", status_code=204)
def delete_wordbook(wb_id: int, db: Session = Depends(get_db)):
    """단어장만 삭제한다. 단어 자체는 통합 단어장에 남는다."""
    wb = db.get(Wordbook, wb_id)
    if not wb:
        raise HTTPException(404, detail="단어장을 찾을 수 없습니다.")
    db.delete(wb)
    db.commit()


# ───── 출처 ─────
@router.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Source, func.count(WordSource.word_id)).join(WordSource, WordSource.source_id == Source.id)
        .group_by(Source.id).order_by(Source.kind, Source.title)
    ).all()
    return [{"id": s.id, "kind": s.kind, "title": s.title, "word_count": n} for s, n in rows]


# ───── 설정 ─────
@router.get("/settings")
def get_settings_values(db: Session = Depends(get_db)):
    return settings_store.get_all(db)


@router.put("/settings")
def put_settings(body: dict[str, Any], db: Session = Depends(get_db)):
    try:
        values = settings_store.update(db, body)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, detail=str(e))
    db.commit()
    return values
