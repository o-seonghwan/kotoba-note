"""노래 가사 어휘 보완 AI 응답 스키마."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "song-v1"
BATCH_SIZE = 60


class SongWordInfo(BaseModel):
    id: int
    meanings_ko: list[str] = Field(default_factory=list, description="기본형의 한국어 뜻 1~3개")
    context_meaning_ko: str | None = Field(default=None, description="이 가사 줄에서의 의미 (짧게)")
    jlpt_estimate: Literal["N5", "N4", "N3", "N2", "N1"] | None = Field(default=None, description="추정 JLPT 수준")

    @field_validator("meanings_ko", mode="before")
    @classmethod
    def _meanings(cls, v):
        if isinstance(v, str):
            v = [v]
        return [str(x).strip()[:100] for x in (v or []) if str(x).strip()][:5]

    @field_validator("context_meaning_ko", mode="before")
    @classmethod
    def _ctx(cls, v):
        if v is None:
            return None
        v = str(v).strip()
        return v[:120] or None

    @field_validator("jlpt_estimate", mode="before")
    @classmethod
    def _jlpt(cls, v):
        if isinstance(v, str):
            v = v.strip().upper()
            return v if v in ("N5", "N4", "N3", "N2", "N1") else None
        return None


class SongEnrichment(BaseModel):
    words: list[SongWordInfo] = Field(default_factory=list)

    @field_validator("words", mode="before")
    @classmethod
    def _drop_invalid(cls, v):
        if not isinstance(v, list):
            return v
        return [w for w in v if isinstance(w, dict) and isinstance(w.get("id"), int)]
