"""학습(플래시카드)·복습·퀴즈·오답 노트 API. AI 없이 모두 동작한다(AI 검토만 선택)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.ai.service import ai_available
from app.database import get_db
from app.schemas.study import (
    AnswerBody, ErrorType, ErrorTypeBody, OverrideBody, QuizCreate, ReviewBody, StudyScope,
)
from app.services import mastery, quiz, study
from app.services import settings_store
from app.srs import scheduler as srs

router = APIRouter(prefix="/api", tags=["study"])


@router.get("/study/summary")
def summary(db: Session = Depends(get_db)):
    if mastery.refresh_overdue(db):
        db.commit()
    return study.summary(db)


@router.post("/study/queue")
def queue(scope: StudyScope, db: Session = Depends(get_db)):
    """학습할 카드 목록. 복습 예정 단어를 신규 단어보다 먼저 넣는다(mixed)."""
    if mastery.refresh_overdue(db):
        db.commit()
    words = study.select_words(db, scope)
    return {"cards": [study.card_payload(w) for w in words], "total": len(words)}


@router.post("/study/review")
def review(body: ReviewBody, db: Session = Depends(get_db)):
    word = study.review_flashcard(db, body.word_id, body.rating, body.direction, body.elapsed_ms)
    db.commit()
    rc = word.review_card
    # 같은 학습 안에서 다시 나올 카드(‘다시’)의 평가 버튼 간격을 새 상태 기준으로 보여 주기 위해 함께 돌려준다
    intervals = {str(k): v for k, v in srs.preview(mastery.card_state(rc)).items()}
    return {"word_id": word.id, "status": word.status, "proficiency": word.proficiency,
            "due": rc.due, "interval_days": rc.interval_days, "state": rc.state, "intervals": intervals}


@router.get("/study/weak")
def weak(db: Session = Depends(get_db), limit: int = Query(50, ge=1, le=500)):
    return study.weak_words(db, limit=limit)


@router.get("/study/mastery-rules")
def mastery_rules(db: Session = Depends(get_db)):
    cfg = settings_store.get_all(db)
    return {k: cfg[k] for k in ("mastery_min_streak", "mastery_min_accuracy", "mastery_min_interval_days")}


# ───────────────────────── 퀴즈 ─────────────────────────

def _quiz_error(e: quiz.QuizError):
    return HTTPException(400, detail=str(e))


@router.post("/quiz/sessions", status_code=201)
def create_quiz(body: QuizCreate, db: Session = Depends(get_db)):
    if mastery.refresh_overdue(db):
        db.flush()
    try:
        s = quiz.create_session(db, body)
    except quiz.QuizError as e:
        db.rollback()
        raise _quiz_error(e)
    db.commit()
    return quiz.session_view(db, s)


@router.get("/quiz/sessions")
def list_quiz(db: Session = Depends(get_db), unfinished: bool = False, limit: int = Query(5, ge=1, le=50),
              mode: Literal["practice", "exam"] = "practice"):
    out = quiz.recent_sessions(db, unfinished_only=unfinished, limit=limit, mode=mode)
    db.commit()  # 시간이 지난 시험의 자동 종료를 저장
    return out


@router.get("/quiz/sessions/{session_id}")
def get_quiz(session_id: int, db: Session = Depends(get_db)):
    s = quiz.get_session(db, session_id)
    if quiz.expire_if_needed(db, s):
        db.commit()
    return quiz.session_view(db, s)


@router.post("/quiz/sessions/{session_id}/answer")
def answer(session_id: int, body: AnswerBody, db: Session = Depends(get_db)):
    try:
        out = quiz.answer(db, session_id, body.index, body.answer, body.choice, body.elapsed_ms)
    except quiz.ExamExpired as e:
        db.commit()  # 자동 종료는 저장
        raise _quiz_error(e)
    except quiz.QuizError as e:
        db.rollback()
        raise _quiz_error(e)
    db.commit()
    return out


@router.post("/quiz/sessions/{session_id}/finish")
def finish(session_id: int, db: Session = Depends(get_db)):
    out = quiz.finish(db, session_id)
    db.commit()
    return out


@router.post("/quiz/results/{result_id}/override")
def override(result_id: int, body: OverrideBody, db: Session = Depends(get_db)):
    try:
        r = quiz.override(db, result_id, body.is_correct)
    except quiz.QuizError as e:
        db.rollback()
        raise _quiz_error(e)
    db.commit()
    return {"result_id": r.id, "is_correct": r.is_correct, "manually_overridden": r.manually_overridden,
            "error_type": r.error_type}


@router.patch("/quiz/results/{result_id}")
def set_error_type(result_id: int, body: ErrorTypeBody, db: Session = Depends(get_db)):
    try:
        r = quiz.set_error_type(db, result_id, body.error_type)
    except quiz.QuizError as e:
        db.rollback()
        raise _quiz_error(e)
    db.commit()
    return {"result_id": r.id, "error_type": r.error_type}


@router.post("/quiz/results/{result_id}/ai-review")
def ai_review(result_id: int, db: Session = Depends(get_db)):
    if not ai_available():
        raise HTTPException(503, detail="AI 기능이 꺼져 있습니다(GEMINI_API_KEY 미설정). 정답 인정 버튼으로 직접 판정할 수 있습니다.")
    try:
        out = quiz.ai_review(db, result_id)
    except quiz.QuizError as e:
        db.rollback()
        raise _quiz_error(e)
    db.commit()
    return out


# ───────────────────────── 오답 노트 ─────────────────────────

@router.get("/mistakes")
def mistakes(db: Session = Depends(get_db), error_type: ErrorType | None = None, unclassified: bool = False,
             weak_only: bool = False):
    return quiz.mistakes(db, error_type="none" if unclassified else error_type, weak_only=weak_only)
