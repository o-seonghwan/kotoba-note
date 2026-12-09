"""활용 설명 보완 AI 응답 스키마."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "conj-v1"


class ConjCorrection(BaseModel):
    form_type: str
    suggested_form: str = Field(description="올바르다고 보는 형태")
    reason_ko: str

    @field_validator("suggested_form", "reason_ko", mode="before")
    @classmethod
    def _s(cls, v):
        return str(v or "").strip()[:200]


class ConjExplain(BaseModel):
    notes_ko: str = Field(description="이 단어 활용의 요점 3문장 이내")
    exceptions_ko: list[str] = Field(default_factory=list, description="예외·주의할 점")
    corrections: list[ConjCorrection] = Field(default_factory=list, description="표에 틀린 활용형이 있을 때만")

    @field_validator("notes_ko", mode="before")
    @classmethod
    def _n(cls, v):
        return str(v or "").strip()[:600]

    @field_validator("exceptions_ko", mode="before")
    @classmethod
    def _e(cls, v):
        return [str(x).strip()[:200] for x in (v or []) if str(x).strip()][:6]
