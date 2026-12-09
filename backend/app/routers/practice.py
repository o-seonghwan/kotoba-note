"""AI 독해·단어 비교 API. 새 지문·비교 설명은 AI가 필요하고, 저장된 지문은 AI 없이도 볼 수 있다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.service import ai_available
from app.database import get_db
from app.models import ReadingPassage
from app.schemas.practice import CompareBody, ReadingCreate, ReadingSaveWord
from app.services import compare as compare_svc
from app.services import reading as reading_svc
from app.services.words import NotFoundError

router = APIRouter(prefix="/api", tags=["practice"])

AI_OFF_READING = "AI 기능이 꺼져 있어 새 지문을 만들 수 없습니다. 저장된 지문은 계속 볼 수 있습니다."
AI_OFF_COMPARE = "AI 기능이 꺼져 있어 단어 비교 설명을 만들 수 없습니다. 이전에 비교한 기록은 볼 수 있습니다."


def _passage(db: Session, pid: int) -> ReadingPassage:
    p = db.get(ReadingPassage, pid)
    if not p:
        raise NotFoundError(f"독해 지문(ID {pid})을 찾을 수 없습니다.")
    return p


@router.get("/reading")
def list_reading(db: Session = Depends(get_db), limit: int = Query(50, ge=1, le=200)):
    rows = db.scalars(select(ReadingPassage).order_by(ReadingPassage.created_at.desc(), ReadingPassage.id.desc()).limit(limit))
    return {"items": [reading_svc.summary(p) for p in rows], "ai_available": ai_available(),
            "topics": reading_svc.TOPICS}


@router.post("/reading", status_code=201)
def create_reading(body: ReadingCreate, db: Session = Depends(get_db)):
    if not ai_available():
        raise HTTPException(503, detail=AI_OFF_READING)
    try:
        p, report = reading_svc.generate(db, level=body.level, length=body.length, topic=body.topic,
                                         word_count=body.word_count, wordbook_id=body.wordbook_id, word_ids=body.word_ids)
    except reading_svc.ReadingError as e:
        db.rollback()
        raise HTTPException(502, detail=str(e))
    db.commit()
    return {**reading_svc.view(db, p), "report": report}


@router.get("/reading/{pid}")
def get_reading(pid: int, db: Session = Depends(get_db)):
    p = _passage(db, pid)
    reading_svc.touch(p)
    db.commit()
    return reading_svc.view(db, p)


@router.delete("/reading/{pid}", status_code=204)
def delete_reading(pid: int, db: Session = Depends(get_db)):
    db.delete(_passage(db, pid))
    db.commit()


@router.post("/reading/{pid}/words")
def save_reading_word(pid: int, body: ReadingSaveWord, db: Session = Depends(get_db)):
    p = _passage(db, pid)
    w, created = reading_svc.save_word(db, p, lemma=body.lemma.strip(), reading=body.reading, pos=body.pos,
                                       meaning=(body.meaning or "").strip() or None, meaning_origin=body.meaning_origin,
                                       context=body.context)
    db.commit()
    return {"word_id": w.id, "created": created, "surface": w.surface, "status": w.status}


@router.post("/compare")
def compare(body: CompareBody, db: Session = Depends(get_db)):
    if not ai_available():
        raise HTTPException(503, detail=AI_OFF_COMPARE)
    try:
        out = compare_svc.compare(db, body.words)
    except ValueError as e:
        raise HTTPException(400, detail=str(e))
    db.commit()
    return out


@router.get("/compare/suggestions")
def compare_suggestions(db: Session = Depends(get_db)):
    return {**compare_svc.suggestions(db), "history": compare_svc.history(db), "ai_available": ai_available()}


@router.post("/compare/cached")
def compare_cached(body: CompareBody, db: Session = Depends(get_db)):
    """이전에 비교한 묶음을 AI 호출 없이 다시 연다 (캐시에 없으면 404)."""
    out = compare_svc.from_history(db, body.words)
    if out is None:
        raise NotFoundError("저장된 비교 결과가 없습니다. (AI 캐시를 지웠다면 다시 비교해 주세요.)")
    return out
