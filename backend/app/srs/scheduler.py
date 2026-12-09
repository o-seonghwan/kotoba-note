"""간격 반복 일정 계산 — FSRS(`fsrs` 6.x, 검증된 공식 라이브러리) 래퍼.

UI·DB와 분리된 순수 함수만 둔다. DB 모델(ReviewCard)과는 `CardState` 로만 주고받는다.

시간 규칙: DB에는 '로컬 시각(naive)'을 저장한다(daily_learning·화면 표시와 같은 기준).
FSRS 라이브러리는 UTC aware datetime 을 요구하므로 경계에서만 변환한다.

퍼징(fuzzing)은 끈다: 평가 버튼에 미리 보여 준 다음 복습 시점과 실제 저장값이 같아야 하기 때문.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler, State

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
RATING_LABEL = {AGAIN: "다시", HARD: "어려움", GOOD: "보통", EASY: "쉬움"}

# 0=신규(아직 한 번도 평가하지 않음) — FSRS Card 에는 없는 상태라 앱에서 따로 둔다
NEW, LEARNING, REVIEW, RELEARNING = 0, 1, 2, 3

_scheduler = Scheduler(desired_retention=0.9, enable_fuzzing=False)


@dataclass(frozen=True)
class CardState:
    state: int = NEW
    step: int | None = None
    stability: float | None = None
    difficulty: float | None = None
    due: datetime | None = None          # 로컬 naive
    last_review: datetime | None = None  # 로컬 naive
    reps: int = 0
    lapses: int = 0
    interval_days: float = 0.0
    last_rating: int | None = None


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.astimezone()).astimezone(timezone.utc)


def _to_local(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone().replace(tzinfo=None)


def _to_fsrs(c: CardState, now_utc: datetime) -> Card:
    if c.state == NEW or c.reps == 0:
        return Card(due=now_utc)
    return Card(state=State(c.state), step=c.step, stability=c.stability, difficulty=c.difficulty,
                due=_to_utc(c.due) or now_utc, last_review=_to_utc(c.last_review))


def review(card: CardState, rating: int, now: datetime | None = None) -> CardState:
    """평가(1~4)를 반영한 새 카드 상태. 입력 카드는 바꾸지 않는다."""
    if rating not in (AGAIN, HARD, GOOD, EASY):
        raise ValueError("평가는 1(다시)~4(쉬움) 중 하나여야 합니다.")
    now = now or datetime.now()
    now_utc = _to_utc(now)
    new, _log = _scheduler.review_card(_to_fsrs(card, now_utc), Rating(rating), review_datetime=now_utc)
    due_local = _to_local(new.due)
    return CardState(
        state=int(new.state), step=new.step, stability=new.stability, difficulty=new.difficulty,
        due=due_local, last_review=now.replace(tzinfo=None),
        reps=card.reps + 1, lapses=card.lapses + (1 if rating == AGAIN and card.state == REVIEW else 0),
        interval_days=round(max((due_local - now.replace(tzinfo=None)).total_seconds(), 0) / 86400, 4),
        last_rating=rating,
    )


def preview(card: CardState, now: datetime | None = None) -> dict[int, float]:
    """각 평가를 골랐을 때 다음 복습까지의 간격(일). 평가 버튼 아래에 보여 준다."""
    now = now or datetime.now()
    return {r: review(card, r, now).interval_days for r in (AGAIN, HARD, GOOD, EASY)}


def is_due(card: CardState, now: datetime | None = None) -> bool:
    now = now or datetime.now()
    return card.reps > 0 and card.due is not None and card.due <= now


def retrievability(card: CardState, now: datetime | None = None) -> float | None:
    """현재 기억 유지 확률(0~1). 한 번도 복습하지 않았으면 None."""
    if card.reps == 0 or card.stability is None:
        return None
    now_utc = _to_utc(now or datetime.now())
    return float(_scheduler.get_card_retrievability(_to_fsrs(card, now_utc), current_datetime=now_utc))
