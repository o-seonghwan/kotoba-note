"""빈칸 문장 생성·검증 AI 응답 스키마."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "cloze-v1"


class ClozeItem(BaseModel):
    word_id: int
    sentence: str = Field(description="정답 단어를 포함한 자연스러운 일본어 문장 1개")
    answer_in_sentence: str = Field(description="문장 안에 실제로 쓰인 그 단어의 형태(활용형 그대로)")
    translation_ko: str
    hint_ko: str | None = Field(default=None, description="정답을 직접 말하지 않는 짧은 힌트")

    @field_validator("sentence", "answer_in_sentence", "translation_ko", mode="before")
    @classmethod
    def _s(cls, v):
        return str(v or "").strip()[:300]


class ClozeGen(BaseModel):
    items: list[ClozeItem] = Field(default_factory=list)


class ClozeCheck(BaseModel):
    word_id: int
    fits: bool = Field(description="정답이 빈칸에 문법·의미상 자연스러운가")
    unique: bool = Field(description="일반적인 다른 단어로는 똑같이 자연스럽지 않은가")
    reason_ko: str | None = None


class ClozeVerify(BaseModel):
    items: list[ClozeCheck] = Field(default_factory=list)
