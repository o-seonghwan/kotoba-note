"""일일 학습 기록(daily_learning) 누적. 실제 활동이 있을 때만 그날 행을 만든다."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyLearning, Word


def today_row(db: Session, day: date | None = None) -> DailyLearning:
    day = day or date.today()
    row = db.scalar(select(DailyLearning).where(DailyLearning.date == day))
    if not row:
        row = DailyLearning(date=day, new_words=0, reviewed_words=0, added_words=0, quiz_questions=0,
                            quiz_correct=0, listening_questions=0, study_seconds=0)
        db.add(row)
        db.flush()
    return row


def add_words(db: Session, n: int) -> None:
    if n > 0:
        today_row(db).added_words += n


def snapshot_mastered(db: Session, row: DailyLearning) -> None:
    """그날의 '암기 완료' 단어 수를 기록한다(누적 암기 그래프용). 학습이 있던 날에만 호출된다."""
    db.flush()
    row.mastered_total = db.scalar(select(func.count()).select_from(Word).where(Word.status == "mastered")) or 0
