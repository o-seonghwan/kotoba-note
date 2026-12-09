"""학습·퀴즈·오답 노트 요청/응답 스키마."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

StudyMode = Literal["mixed", "due", "new", "wrong", "favorite", "weak", "all"]
Direction = Literal["jp_ko", "ko_jp", "kanji_kana", "kana_kanji", "audio_meaning", "example_word"]
QuestionType = Literal[
    "mc_meaning", "mc_word", "mc_reading", "mc_kanji", "mc_listen",
    "in_meaning", "in_word", "in_reading", "in_kanji", "listen_input",
    "conj_mc", "conj_input", "cloze_mc", "cloze_input",
]
ConjForm = Literal["masu", "te", "ta", "nai", "potential", "passive", "causative", "volitional", "imperative",
                   "conditional", "negative", "past", "past_negative"]
ErrorType = Literal["meaning", "reading", "kanji", "confusion", "conjugation", "listening"]


class StudyScope(BaseModel):
    mode: StudyMode = "mixed"
    wordbook_id: int | None = None
    song_id: int | None = None
    song_filter: Literal["all", "unknown", "frequent", "wrong"] = "all"
    jlpt: list[str] = Field(default_factory=list, max_length=6)
    pos: list[str] = Field(default_factory=list, max_length=20)
    word_ids: list[int] = Field(default_factory=list, max_length=1000)
    limit: int = Field(20, ge=1, le=200)
    shuffle: bool = True


class ReviewBody(BaseModel):
    word_id: int
    rating: int = Field(ge=1, le=4)
    direction: Direction = "jp_ko"
    elapsed_ms: int | None = Field(None, ge=0, le=3_600_000)


class QuizCreate(BaseModel):
    scope: StudyScope = Field(default_factory=StudyScope)
    types: list[QuestionType] = Field(default_factory=lambda: ["mc_meaning"], min_length=1, max_length=14)
    mode: Literal["practice", "exam"] = "practice"
    time_limit_sec: int | None = Field(None, ge=60, le=7200)  # 시험 모드 제한 시간
    conj_forms: list[ConjForm] = Field(default_factory=list, max_length=13)  # 비우면 전체 활용형
    cloze_ai: bool = False  # 예문이 없는 단어는 AI로 문장을 만들고 검증해 출제


class AnswerBody(BaseModel):
    index: int = Field(ge=0)
    answer: str | None = Field(None, max_length=200)
    choice: int | None = Field(None, ge=0, le=9)
    elapsed_ms: int | None = Field(None, ge=0, le=3_600_000)


class OverrideBody(BaseModel):
    is_correct: bool


class ErrorTypeBody(BaseModel):
    error_type: ErrorType | None = None
