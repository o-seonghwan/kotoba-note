"""사진 스캔 AI 응답 스키마 (Gemini 구조화 출력 + 서버 측 Pydantic 검증)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PROMPT_VERSION = "scan-v1"

ImageField = Literal["surface", "reading", "meaning", "pos", "example", "example_translation"]
PosCode = Literal["noun", "verb", "i_adj", "na_adj", "adverb", "pronoun", "particle", "auxiliary", "conjunction",
                  "interjection", "prenominal", "prefix", "suffix", "counter", "proper_noun", "expression", "other"]


class ScanWord(BaseModel):
    surface: str = Field(description="이미지에 적힌 그대로의 일본어 표기 (활용형이면 활용형 그대로)")
    lemma: str | None = Field(default=None, description="사전 기본형. 동사·형용사 활용형이면 기본형(食べました→食べる)")
    kanji: str | None = Field(default=None, description="한자 표기 (있을 때만)")
    reading_hiragana: str | None = Field(default=None, description="기본형의 히라가나 읽기")
    meanings_ko: list[str] = Field(default_factory=list, description="한국어 뜻 목록")
    pos: PosCode | None = Field(default=None, description="품사 코드")
    jlpt_estimate: Literal["N5", "N4", "N3", "N2", "N1"] | None = Field(default=None, description="추정 JLPT 수준")
    example_sentence: str | None = Field(default=None, description="이미지에 실제로 적힌 예문만. 없으면 null")
    example_translation: str | None = Field(default=None, description="예문의 한국어 해석")
    confidence: float = Field(default=0.5, description="이 항목 인식 신뢰도 0~1")
    needs_review: bool = Field(default=False, description="흐리거나 손글씨가 애매하는 등 사용자가 확인해야 하면 true")
    review_reason: str | None = Field(default=None, description="검토가 필요한 이유 (한국어)")
    from_image: list[ImageField] = Field(default_factory=list,
                                         description="이미지에 실제로 적혀 있던 필드 목록. AI가 보충한 필드는 넣지 않는다")

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp(cls, v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return 0.5
        return max(0.0, min(1.0, v))

    @field_validator("surface")
    @classmethod
    def _surface(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("빈 표기")
        return v[:100]

    @field_validator("meanings_ko", mode="before")
    @classmethod
    def _meanings(cls, v):
        if isinstance(v, str):
            v = [v]
        return [str(x).strip()[:300] for x in (v or []) if str(x).strip()][:10]


class ScanResult(BaseModel):
    is_vocabulary_image: bool = Field(default=True, description="일본어 단어·문장이 있는 이미지인지")
    image_note: str | None = Field(default=None, description="이미지 상태에 대한 짧은 한국어 메모(흐림, 일부 잘림 등)")
    words: list[ScanWord] = Field(default_factory=list)

    @field_validator("words", mode="before")
    @classmethod
    def _drop_invalid(cls, v):
        # 표기가 비어 있는 항목은 버리고 나머지는 살린다 (전체 실패 방지)
        if not isinstance(v, list):
            return v
        return [w for w in v if isinstance(w, dict) and str(w.get("surface") or "").strip()][:200]
