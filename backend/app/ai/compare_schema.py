"""비슷한 단어 비교 AI 응답 스키마."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "compare-v1"
Formality = Literal["casual", "neutral", "polite", "formal", "written"]


def _s(v, n: int) -> str:
    return str(v or "").strip()[:n]


class CompareWord(BaseModel):
    word: str = Field(description="입력한 단어 표기 그대로")
    reading: str = ""
    meaning_ko: str = ""
    nuance_ko: str = Field("", description="핵심 의미와 다른 단어와의 차이")
    usage_ko: str = Field("", description="주로 쓰는 상황·함께 쓰는 말")
    frequency_note_ko: str = Field("", description="사용 빈도에 대한 질적 설명. 숫자·퍼센트·순위 금지")
    formality: Formality | None = None

    @field_validator("word", "reading", mode="before")
    @classmethod
    def _w(cls, v):
        return _s(v, 50)

    @field_validator("meaning_ko", "nuance_ko", "usage_ko", "frequency_note_ko", mode="before")
    @classmethod
    def _t(cls, v):
        return _s(v, 400)

    @field_validator("formality", mode="before")
    @classmethod
    def _f(cls, v):
        return v if v in ("casual", "neutral", "polite", "formal", "written") else None


class CompareExample(BaseModel):
    word: str
    sentence: str
    translation_ko: str = ""


class CompareQuiz(BaseModel):
    sentence: str = Field(description="빈칸(＿＿)이 하나 있는 일본어 문장")
    answer: str = Field(description="정답 단어(비교한 단어 중 하나, 입력 표기 그대로)")
    translation_ko: str = ""
    explanation_ko: str = ""


class CompareResult(BaseModel):
    words: list[CompareWord] = Field(default_factory=list)
    difference_ko: str = Field("", description="한눈에 보는 차이 요약")
    examples: list[CompareExample] = Field(default_factory=list)
    mistakes_ko: list[str] = Field(default_factory=list, description="한국인이 자주 하는 실수")
    quiz: list[CompareQuiz] = Field(default_factory=list)

    @field_validator("mistakes_ko", mode="before")
    @classmethod
    def _m(cls, v):
        return [_s(x, 300) for x in (v or []) if str(x or "").strip()][:6]
