"""주관식 답안 AI 검토 응답 스키마."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "quiz-review-v1"


class QuizReview(BaseModel):
    verdict: Literal["correct", "incorrect", "uncertain"]
    explanation_ko: str = Field(description="2문장 이내 한국어 설명")

    @field_validator("explanation_ko", mode="before")
    @classmethod
    def _trim(cls, v):
        return str(v or "").strip()[:400]
