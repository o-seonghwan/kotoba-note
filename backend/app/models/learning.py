"""학습 관련: review_cards, review_logs, quiz_sessions, quiz_results, reading_passages,
daily_learning, settings, ai_cache."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    UniqueConstraint, JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.tenancy import Owned


class ReviewCard(Owned, Base):
    """FSRS 학습 상태. 단어당 하나."""

    __tablename__ = "review_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), unique=True)
    due: Mapped[datetime | None] = mapped_column(DateTime, index=True)  # 다음 복습 예정
    last_review: Mapped[datetime | None] = mapped_column(DateTime)
    stability: Mapped[float | None] = mapped_column(Float)  # 기억 안정성
    difficulty: Mapped[float | None] = mapped_column(Float)  # 기억 난이도
    state: Mapped[int] = mapped_column(Integer, default=0)  # 0=new 1=learning 2=review 3=relearning
    step: Mapped[int | None] = mapped_column(Integer)
    interval_days: Mapped[float] = mapped_column(Float, default=0)
    last_rating: Mapped[int | None] = mapped_column(Integer)  # 1 Again 2 Hard 3 Good 4 Easy
    reps: Mapped[int] = mapped_column(Integer, default=0)
    lapses: Mapped[int] = mapped_column(Integer, default=0)
    word: Mapped["Word"] = relationship(back_populates="review_card")  # noqa: F821


class ReviewLog(Owned, Base):
    __tablename__ = "review_logs"
    __table_args__ = (Index("ix_review_logs_reviewed_at", "reviewed_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(30), default="flashcard")  # 학습 방향/퀴즈 유형
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    due_before: Mapped[datetime | None] = mapped_column(DateTime)
    due_after: Mapped[datetime | None] = mapped_column(DateTime)


class QuizSession(Owned, Base):
    __tablename__ = "quiz_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(20), default="practice")  # practice / exam / flashcard
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # 유형·범위·문제 수·제한시간
    questions: Mapped[list] = mapped_column(JSON, default=list)  # 출제된 문제(이어하기용)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    total: Mapped[int] = mapped_column(Integer, default=0)
    correct: Mapped[int] = mapped_column(Integer, default=0)
    duration_sec: Mapped[int | None] = mapped_column(Integer)
    results: Mapped[list[QuizResult]] = relationship(back_populates="session", cascade="all, delete-orphan")


class QuizResult(Owned, Base):
    __tablename__ = "quiz_results"
    __table_args__ = (Index("ix_quiz_results_word_correct", "word_id", "is_correct"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("quiz_sessions.id", ondelete="CASCADE"), index=True)
    word_id: Mapped[int | None] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"))
    question_type: Mapped[str] = mapped_column(String(30))
    prompt: Mapped[str] = mapped_column(Text)
    user_answer: Mapped[str | None] = mapped_column(Text)
    correct_answer: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    manually_overridden: Mapped[bool] = mapped_column(Boolean, default=False)
    error_type: Mapped[str | None] = mapped_column(String(30))  # 확실하지 않으면 NULL(사용자 선택)
    ai_explanation: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    session: Mapped[QuizSession | None] = relationship(back_populates="results")


class ReadingPassage(Owned, Base):
    __tablename__ = "reading_passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    level: Mapped[str] = mapped_column(String(4))
    topic: Mapped[str] = mapped_column(String(50))
    body: Mapped[str] = mapped_column(Text)
    translation: Mapped[str | None] = mapped_column(Text)
    furigana: Mapped[list] = mapped_column(JSON, default=list)  # 토큰별 읽기
    questions: Mapped[list] = mapped_column(JSON, default=list)
    word_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime)


class DailyLearning(Owned, Base):
    """실제 학습한 날에만 행이 생긴다. 학습하지 않은 날 기록을 임의 생성하지 않는다."""

    __tablename__ = "daily_learning"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_daily_user_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    new_words: Mapped[int] = mapped_column(Integer, default=0)  # 처음 학습한 단어
    reviewed_words: Mapped[int] = mapped_column(Integer, default=0)
    added_words: Mapped[int] = mapped_column(Integer, default=0)  # 단어장에 등록한 단어
    quiz_questions: Mapped[int] = mapped_column(Integer, default=0)
    quiz_correct: Mapped[int] = mapped_column(Integer, default=0)
    listening_questions: Mapped[int] = mapped_column(Integer, default=0)
    study_seconds: Mapped[int] = mapped_column(Integer, default=0)
    # 그날 마지막 학습 시점의 '암기 완료' 단어 수 스냅샷 (6단계부터 기록, 이전 날짜는 NULL)
    mastered_total: Mapped[int | None] = mapped_column(Integer)


class Setting(Owned, Base):
    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_settings_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100))
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AICache(Owned, Base):
    __tablename__ = "ai_cache"
    __table_args__ = (UniqueConstraint("user_id", "cache_key", name="uq_ai_cache_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cache_key: Mapped[str] = mapped_column(String(64))  # sha256(task+model+input)
    task: Mapped[str] = mapped_column(String(50), index=True)
    model: Mapped[str] = mapped_column(String(100))
    response: Mapped[dict | list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
