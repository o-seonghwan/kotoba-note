"""숙련도 5단계·숙련도 점수 계산.

본 횟수만으로 정하지 않고 다음을 함께 본다:
  최근 정답률(최근 10회), 연속 정답, 최근 학습일, FSRS 평가·기억 안정성, 장기 복습 성공 여부.

판정 순서 (설정 화면에 같은 내용을 보여 준다):
  1. 한 번도 학습하지 않음                                  → 미학습
  2. 마지막 결과가 오답/다시                               → 복습 필요
  3. 연속 정답 ≥ N, 최근 정답률 ≥ A, 간격 D일 이상에서 복습 성공 → 암기 완료
  4. 복습 예정일이 지남(졸업한 카드) 또는 최근 정답률 60% 미만(4회 이상) → 복습 필요
  5. 학습 기록 3회 미만                                     → 학습 시작
  6. 그 외                                                → 학습 중
암기 완료는 고정되지 않는다 — 다음 결과가 오답이면 2번에 걸려 '복습 필요'로 내려간다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import QuizResult, ReviewCard, ReviewLog, Word
from app.services import settings_store
from app.srs.scheduler import REVIEW, CardState

RECENT_N = 10
FLASHCARD_MODES_PREFIX = "flash"  # review_logs.mode: flash:<방향> / quiz:<유형>


@dataclass
class MasteryInputs:
    events: list[bool]               # 최근 결과(과거→최근), 최대 RECENT_N
    total_events: int
    streak: int
    last_studied_at: datetime | None
    card: CardState
    longest_success_gap_days: float  # 복습 성공 시 직전 복습으로부터 지난 최대 일수


def card_state(rc: ReviewCard | None) -> CardState:
    if rc is None:
        return CardState()
    return CardState(state=rc.state or 0, step=rc.step, stability=rc.stability, difficulty=rc.difficulty,
                     due=rc.due, last_review=rc.last_review, reps=rc.reps or 0, lapses=rc.lapses or 0,
                     interval_days=rc.interval_days or 0, last_rating=rc.last_rating)


def recent_accuracy(events: list[bool]) -> float | None:
    return sum(events) / len(events) if events else None


def decide_status(m: MasteryInputs, cfg: dict, now: datetime) -> str:
    if m.total_events == 0:
        return "unlearned"
    if m.events and not m.events[-1]:
        return "review_needed"
    acc = recent_accuracy(m.events) or 0.0
    if (m.streak >= cfg["mastery_min_streak"] and acc >= cfg["mastery_min_accuracy"]
            and m.longest_success_gap_days >= cfg["mastery_min_interval_days"]):
        return "mastered"
    overdue = m.card.state == REVIEW and m.card.due is not None and m.card.due < now
    if overdue or (len(m.events) >= 4 and acc < 0.6):
        return "review_needed"
    if m.total_events < 3:
        return "started"
    return "learning"


def proficiency_score(m: MasteryInputs, cfg: dict, now: datetime) -> float:
    """0~100. 정답률 40 + 연속 정답 20 + 기억 안정성 25 + 최근성 15."""
    if m.total_events == 0:
        return 0.0
    acc = recent_accuracy(m.events) or 0.0
    streak = min(m.streak / max(cfg["mastery_min_streak"], 1), 1.0)
    stab = min((m.card.stability or 0) / max(cfg["mastery_min_interval_days"], 1), 1.0)
    recency = 0.0
    if m.last_studied_at:
        days = (now - m.last_studied_at).total_seconds() / 86400
        recency = 1.0 if days <= 7 else max(0.0, 1 - (days - 7) / 53)
    return round(100 * (0.40 * acc + 0.20 * streak + 0.25 * stab + 0.15 * recency), 1)


def gather(db: Session, word: Word) -> MasteryInputs:
    # 플래시카드 평가(review_logs 중 flash:*) + 퀴즈 결과(quiz_results). 퀴즈가 SRS에 반영될 때 남는
    # review_logs(quiz:*)는 quiz_results 와 같은 사건이라 정답률 집계에서는 빼서 이중 계산을 막는다.
    flash = db.execute(
        select(ReviewLog.reviewed_at, ReviewLog.rating).where(
            ReviewLog.word_id == word.id, ReviewLog.mode.like(f"{FLASHCARD_MODES_PREFIX}%"))
        .order_by(ReviewLog.reviewed_at.desc(), ReviewLog.id.desc()).limit(RECENT_N)).all()
    quiz = db.execute(
        select(QuizResult.answered_at, QuizResult.is_correct).where(
            QuizResult.word_id == word.id, QuizResult.question_type.not_like("conj_%"))
        .order_by(QuizResult.answered_at.desc(), QuizResult.id.desc()).limit(RECENT_N)).all()
    merged = sorted([(t, r >= 2) for t, r in flash] + [(t, bool(c)) for t, c in quiz], key=lambda x: x[0])
    events = [ok for _, ok in merged][-RECENT_N:]

    logs = db.execute(select(ReviewLog.reviewed_at, ReviewLog.rating).where(ReviewLog.word_id == word.id)
                      .order_by(ReviewLog.reviewed_at.asc(), ReviewLog.id.asc())).all()
    gap = 0.0
    for prev, cur in zip(logs, logs[1:]):
        if cur.rating >= 2:
            gap = max(gap, (cur.reviewed_at - prev.reviewed_at).total_seconds() / 86400)

    return MasteryInputs(events=events, total_events=word.study_count or 0, streak=word.streak or 0,
                         last_studied_at=word.last_studied_at, card=card_state(word.review_card),
                         longest_success_gap_days=gap)


def recompute(db: Session, word: Word, now: datetime | None = None, cfg: dict | None = None) -> None:
    now = now or datetime.now()
    cfg = cfg or settings_store.get_all(db)
    db.flush()
    m = gather(db, word)
    word.status = decide_status(m, cfg, now)
    word.proficiency = proficiency_score(m, cfg, now)


def refresh_overdue(db: Session, now: datetime | None = None) -> int:
    """복습 예정일이 지난 졸업 카드의 상태를 '복습 필요'로 (학습 시작·학습 중 단어만).
    암기 완료 단어는 다음 복습 결과로만 바뀐다."""
    now = now or datetime.now()
    overdue_ids = select(ReviewCard.word_id).where(ReviewCard.state == REVIEW, ReviewCard.due < now)
    res = db.execute(update(Word).where(Word.id.in_(overdue_ids), Word.status.in_(("started", "learning")))
                     .values(status="review_needed").execution_options(synchronize_session=False))
    return res.rowcount or 0
