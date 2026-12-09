"""AI 독해 지문 생성 응답 스키마."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "reading-v1"


def _s(v, n: int) -> str:
    return str(v or "").strip()[:n]


class GlossItem(BaseModel):
    word: str = Field(description="지문에 나온 단어의 사전 기본형")
    reading: str = Field("", description="기본형의 히라가나 읽기")
    meaning_ko: str = Field("", description="이 지문에서의 한국어 뜻(짧게)")

    @field_validator("word", "reading", mode="before")
    @classmethod
    def _w(cls, v):
        return _s(v, 50)

    @field_validator("meaning_ko", mode="before")
    @classmethod
    def _m(cls, v):
        return _s(v, 100)


class ComprehensionQ(BaseModel):
    question_ko: str
    choices_ko: list[str] = Field(description="보기 4개")
    answer_index: int = Field(description="정답 보기 번호(0부터)")
    explanation_ko: str = ""

    @field_validator("choices_ko", mode="before")
    @classmethod
    def _c(cls, v):
        return [_s(x, 200) for x in (v or [])][:4]


class ClozeQ(BaseModel):
    sentence: str = Field(description="지문 안의 문장을 그대로")
    answer: str = Field(description="그 문장에서 빈칸으로 만들 부분(문장에 그대로 있는 표기)")
    choices: list[str] = Field(description="일본어 보기 4개(정답 포함)")
    explanation_ko: str = ""

    @field_validator("choices", mode="before")
    @classmethod
    def _c(cls, v):
        return [_s(x, 50) for x in (v or [])][:4]


class ReadingGen(BaseModel):
    title: str
    body: str = Field(description="일본어 지문. 문단은 줄바꿈으로 구분")
    translation_ko: str = Field(description="지문 전체의 자연스러운 한국어 번역")
    used_words: list[str] = Field(default_factory=list, description="지문에 실제로 넣은 요청 단어(입력 표기 그대로)")
    glossary: list[GlossItem] = Field(default_factory=list)
    comprehension: list[ComprehensionQ] = Field(default_factory=list)
    cloze: list[ClozeQ] = Field(default_factory=list)

    @field_validator("title", mode="before")
    @classmethod
    def _t(cls, v):
        return _s(v, 200)
