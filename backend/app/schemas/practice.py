"""독해·단어 비교 요청 스키마."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["N5", "N4", "N3", "N2", "N1"]
Topic = Literal["daily", "travel", "school", "work", "food", "hobby", "culture", "free"]


class ReadingCreate(BaseModel):
    level: Level = "N4"
    length: Literal["short", "medium", "long"] = "short"
    topic: Topic = "daily"
    word_count: int = Field(5, ge=0, le=15)  # 지문에 넣을 단어장 단어 수
    wordbook_id: int | None = None
    word_ids: list[int] = Field(default_factory=list, max_length=15)


class ReadingSaveWord(BaseModel):
    lemma: str = Field(min_length=1, max_length=100)
    reading: str | None = Field(None, max_length=200)
    pos: str | None = Field(None, max_length=30)
    meaning: str | None = Field(None, max_length=300)
    meaning_origin: Literal["ai", "user"] = "user"
    context: str | None = Field(None, max_length=500)


class CompareBody(BaseModel):
    words: list[str] = Field(min_length=2, max_length=4)
