"""활용 학습 API: 대상 단어 목록, 단어별 활용표(규칙), AI 설명(선택)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.service import ai_available
from app.database import get_db
from app.models import Word
from app.nlp import conjugate as cj
from app.services import conjugation
from app.services.words import NotFoundError

router = APIRouter(prefix="/api/conjugation", tags=["conjugation"])


def _word(db: Session, word_id: int) -> Word:
    w = db.scalar(select(Word).where(Word.id == word_id).options(selectinload(Word.meanings)))
    if not w:
        raise NotFoundError(f"단어(ID {word_id})를 찾을 수 없습니다.")
    if w.pos not in conjugation.CONJ_POS:
        raise HTTPException(400, detail="동사·い형용사·な형용사만 활용표를 만들 수 있습니다. 단어의 품사를 확인해 주세요.")
    return w


@router.get("/rules")
def rules():
    return {"verb_forms": cj.VERB_FORMS, "adj_forms": cj.ADJ_FORMS, "labels": cj.FORM_LABEL,
            "groups": [{"code": k, "label": cj.GROUP_LABEL[k], "rule": cj.GROUP_RULES.get(k)} for k in cj.GROUP_LABEL]}


@router.get("/words")
def words(db: Session = Depends(get_db), pos: str | None = None, q: str | None = Query(None, max_length=50),
          limit: int = Query(300, ge=1, le=1000)):
    return conjugation.targets(db, pos, q, limit)


@router.get("/{word_id}")
def word_table(word_id: int, db: Session = Depends(get_db)):
    return conjugation.table(_word(db, word_id))


@router.post("/{word_id}/ai-explain")
def ai_explain(word_id: int, db: Session = Depends(get_db)):
    if not ai_available():
        raise HTTPException(503, detail="AI 기능이 꺼져 있습니다. 규칙으로 만든 활용표는 그대로 볼 수 있습니다.")
    w = _word(db, word_id)
    try:
        out = conjugation.ai_explain(db, w)
    except cj.ConjugationError as e:
        raise HTTPException(400, detail=str(e))
    db.commit()
    return out
