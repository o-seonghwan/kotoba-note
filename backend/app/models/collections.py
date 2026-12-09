"""단어장·출처·노래·스캔 기록: wordbooks, wordbook_words, sources, word_sources,
songs, song_words, scan_history."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.tenancy import Owned


class Wordbook(Owned, Base):
    __tablename__ = "wordbooks"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_wordbooks_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="custom")  # custom / song
    song_id: Mapped[int | None] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    words: Mapped[list["Word"]] = relationship(secondary="wordbook_words")  # noqa: F821


class WordbookWord(Owned, Base):
    __tablename__ = "wordbook_words"

    wordbook_id: Mapped[int] = mapped_column(ForeignKey("wordbooks.id", ondelete="CASCADE"), primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), primary_key=True, index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Source(Owned, Base):
    """단어 출처. kind: manual / image / song / import / reading"""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    words: Mapped[list["Word"]] = relationship(secondary="word_sources", back_populates="sources")  # noqa: F821


class WordSource(Owned, Base):
    __tablename__ = "word_sources"

    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True, index=True)
    context: Mapped[str | None] = mapped_column(Text)  # 출처에서의 문장/형태(짧게)
    added_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Song(Owned, Base):
    __tablename__ = "songs"
    __table_args__ = (UniqueConstraint("user_id", "external_id", name="uq_songs_user_external"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(100))  # 검색 서비스의 트랙 ID
    title: Mapped[str] = mapped_column(String(300))
    artist: Mapped[str] = mapped_column(String(300), default="")
    album: Mapped[str | None] = mapped_column(String(300))
    release_date: Mapped[str | None] = mapped_column(String(30))
    artwork_url: Mapped[str | None] = mapped_column(String(500))
    service_url: Mapped[str | None] = mapped_column(String(500))
    lyrics_source: Mapped[str | None] = mapped_column(String(30))  # paste / txt / image
    analysis_summary: Mapped[dict] = mapped_column(JSON, default=dict)  # 통계(가사 원문 아님)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    last_studied_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SongWord(Owned, Base):
    __tablename__ = "song_words"

    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), primary_key=True, index=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    surface_forms: Mapped[list] = mapped_column(JSON, default=list)  # 실제 사용 형태 ["会いたくて", ...]
    context_meaning: Mapped[str | None] = mapped_column(Text)
    importance: Mapped[int] = mapped_column(Integer, default=0)


class ScanHistory(Owned, Base):
    """이미지 스캔 기록 — 원본 이미지는 기본적으로 저장하지 않고 메타 정보만 남긴다."""

    __tablename__ = "scan_history"
    __table_args__ = (UniqueConstraint("user_id", "image_hash", "model", name="uq_scan_image_model"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(300))
    image_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(20), default="analyzed")  # analyzed / committed / failed
    extracted_count: Mapped[int] = mapped_column(Integer, default=0)
    saved_count: Mapped[int] = mapped_column(Integer, default=0)
    stored_image_path: Mapped[str | None] = mapped_column(String(500))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
