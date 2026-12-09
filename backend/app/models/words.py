"""단어 관련 테이블: words, word_readings, word_meanings, word_examples,
word_conjugations, word_relations, tags, word_tags."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.tenancy import Owned

# 값의 출처 구분 — 원본(이미지·가사)에서 추출한 정보와 AI 생성 정보를 구분하기 위해 사용
ORIGINS = ("user", "image", "lyrics", "ai", "import", "rule")

# 숙련도 5단계
STATUSES = ("unlearned", "started", "learning", "review_needed", "mastered")


class Word(Owned, Base):
    __tablename__ = "words"
    __table_args__ = (
        # 같은 기본형·읽기·품사라도 '별도 단어로 저장'을 고르면 sense_group 을 늘려 따로 보관한다
        UniqueConstraint("user_id", "lemma_norm", "reading_norm", "pos", "sense_group", name="uq_words_identity"),
        Index("ix_words_lemma_norm", "lemma_norm"),
        Index("ix_words_reading_norm", "reading_norm"),
        Index("ix_words_status", "status"),
        Index("ix_words_jlpt", "jlpt_level"),
        Index("ix_words_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 필수 정보
    surface: Mapped[str] = mapped_column(String(100))  # 대표 일본어 표기
    lemma: Mapped[str] = mapped_column(String(100))  # 사전 기본형
    # 선택 정보
    kanji: Mapped[str | None] = mapped_column(String(100))
    hiragana: Mapped[str | None] = mapped_column(String(200))
    katakana: Mapped[str | None] = mapped_column(String(200))
    pos: Mapped[str] = mapped_column(String(30), default="")  # 품사
    jlpt_level: Mapped[str | None] = mapped_column(String(4))  # 추정 N5~N1
    verb_group: Mapped[str | None] = mapped_column(String(10))  # godan/ichidan/irregular
    adjective_type: Mapped[str | None] = mapped_column(String(10))  # i / na
    memo: Mapped[str | None] = mapped_column(Text)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    sense_group: Mapped[int] = mapped_column(Integer, default=0)

    # 중복 판정·검색용 정규화 값
    lemma_norm: Mapped[str] = mapped_column(String(100))
    reading_norm: Mapped[str] = mapped_column(String(200), default="")

    # 학습 상태 (상세 SRS 정보는 review_cards)
    status: Mapped[str] = mapped_column(String(20), default="unlearned")
    proficiency: Mapped[float] = mapped_column(Float, default=0.0)  # 0~100
    study_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    streak: Mapped[int] = mapped_column(Integer, default=0)
    last_studied_at: Mapped[datetime | None] = mapped_column(DateTime)

    # 필드별 출처 {"hiragana": "image", "jlpt_level": "ai", ...}
    field_origins: Mapped[dict] = mapped_column(JSON, default=dict)
    # 사용자가 직접 수정한 필드 목록 — AI 보완 시 덮어쓰지 않는다
    user_edited: Mapped[list] = mapped_column(JSON, default=list)
    # AI 부가 정보(격식/구어, 사용 상황, 자주 하는 실수 등)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    readings: Mapped[list[WordReading]] = relationship(back_populates="word", cascade="all, delete-orphan", order_by="WordReading.position")
    meanings: Mapped[list[WordMeaning]] = relationship(back_populates="word", cascade="all, delete-orphan", order_by="WordMeaning.position")
    examples: Mapped[list[WordExample]] = relationship(back_populates="word", cascade="all, delete-orphan", order_by="WordExample.id")
    conjugations: Mapped[list[WordConjugation]] = relationship(back_populates="word", cascade="all, delete-orphan")
    relations: Mapped[list[WordRelation]] = relationship(back_populates="word", cascade="all, delete-orphan", foreign_keys="WordRelation.word_id")
    tags: Mapped[list[Tag]] = relationship(secondary="word_tags", back_populates="words", order_by="Tag.name")
    sources: Mapped[list["Source"]] = relationship(secondary="word_sources", back_populates="words")  # noqa: F821
    review_card: Mapped["ReviewCard | None"] = relationship(back_populates="word", cascade="all, delete-orphan", uselist=False)  # noqa: F821


class WordReading(Owned, Base):
    __tablename__ = "word_readings"
    __table_args__ = (UniqueConstraint("word_id", "reading", name="uq_word_reading"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    reading: Mapped[str] = mapped_column(String(200))  # 히라가나
    position: Mapped[int] = mapped_column(Integer, default=0)
    origin: Mapped[str] = mapped_column(String(10), default="user")
    word: Mapped[Word] = relationship(back_populates="readings")


class WordMeaning(Owned, Base):
    __tablename__ = "word_meanings"
    __table_args__ = (UniqueConstraint("word_id", "meaning", name="uq_word_meaning"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    meaning: Mapped[str] = mapped_column(String(300))  # 한국어 뜻
    note: Mapped[str | None] = mapped_column(String(300))  # 문맥 설명
    position: Mapped[int] = mapped_column(Integer, default=0)
    origin: Mapped[str] = mapped_column(String(10), default="user")
    word: Mapped[Word] = relationship(back_populates="meanings")


class WordExample(Owned, Base):
    __tablename__ = "word_examples"

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    sentence: Mapped[str] = mapped_column(Text)
    translation: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="basic")  # basic/daily/source
    origin: Mapped[str] = mapped_column(String(10), default="user")
    word: Mapped[Word] = relationship(back_populates="examples")


class WordConjugation(Owned, Base):
    __tablename__ = "word_conjugations"
    __table_args__ = (UniqueConstraint("word_id", "form_type", name="uq_word_conj"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    form_type: Mapped[str] = mapped_column(String(30))  # masu, te, ta, nai ...
    form: Mapped[str] = mapped_column(String(100))
    reading: Mapped[str | None] = mapped_column(String(200))
    origin: Mapped[str] = mapped_column(String(10), default="rule")
    word: Mapped[Word] = relationship(back_populates="conjugations")


class WordRelation(Owned, Base):
    __tablename__ = "word_relations"
    __table_args__ = (UniqueConstraint("word_id", "relation_type", "target_text", name="uq_word_relation"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    relation_type: Mapped[str] = mapped_column(String(20))  # synonym / antonym / related / collocation
    target_text: Mapped[str] = mapped_column(String(200))
    target_word_id: Mapped[int | None] = mapped_column(ForeignKey("words.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)  # 유의어와의 차이 등
    origin: Mapped[str] = mapped_column(String(10), default="user")
    word: Mapped[Word] = relationship(back_populates="relations", foreign_keys=[word_id])


class Tag(Owned, Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_tags_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    color: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    words: Mapped[list[Word]] = relationship(secondary="word_tags", back_populates="tags")


class WordTag(Owned, Base):
    __tablename__ = "word_tags"

    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True)
