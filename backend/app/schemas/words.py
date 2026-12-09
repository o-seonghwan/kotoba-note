"""단어 요청·응답 스키마. 필수: surface(일본어 표기). 나머지는 선택 — 정보가 부족해도 저장 가능."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Origin = Literal["user", "image", "lyrics", "ai", "import", "rule"]
JLPT = Literal["N5", "N4", "N3", "N2", "N1"]
Status = Literal["unlearned", "started", "learning", "review_needed", "mastered"]
RelationType = Literal["synonym", "antonym", "related", "collocation"]
DuplicateAction = Literal["keep_existing", "add_meaning", "update_existing", "add_source", "save_separate", "skip"]


def _strip(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class MeaningIn(BaseModel):
    meaning: str = Field(min_length=1, max_length=300)
    note: str | None = Field(default=None, max_length=300)
    origin: Origin = "user"

    _s = field_validator("meaning", "note")(_strip)


class ExampleIn(BaseModel):
    sentence: str = Field(min_length=1, max_length=1000)
    translation: str | None = Field(default=None, max_length=1000)
    kind: Literal["basic", "daily", "source"] = "basic"
    origin: Origin = "user"


class RelationIn(BaseModel):
    relation_type: RelationType
    target_text: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=1000)
    origin: Origin = "user"


class WordBase(BaseModel):
    lemma: str | None = Field(default=None, max_length=100)
    kanji: str | None = Field(default=None, max_length=100)
    hiragana: str | None = Field(default=None, max_length=200)
    katakana: str | None = Field(default=None, max_length=200)
    pos: str | None = Field(default=None, max_length=30)
    jlpt_level: JLPT | None = None
    verb_group: Literal["godan", "ichidan", "irregular"] | None = None
    adjective_type: Literal["i", "na"] | None = None
    memo: str | None = Field(default=None, max_length=5000)
    favorite: bool | None = None

    _s = field_validator("lemma", "kanji", "hiragana", "katakana", "pos", "memo", mode="before")(
        lambda v: _strip(v) if isinstance(v, str) else v
    )

    @field_validator("jlpt_level", mode="before")
    @classmethod
    def _jlpt(cls, v):
        if isinstance(v, str):
            v = v.strip().upper()
            if not v:
                return None
            if v.isdigit():
                v = f"N{v}"
        return v


class WordCreate(WordBase):
    surface: str = Field(min_length=1, max_length=100)
    meanings: list[MeaningIn] = Field(default_factory=list, max_length=30)
    extra_readings: list[str] = Field(default_factory=list, max_length=10)
    examples: list[ExampleIn] = Field(default_factory=list, max_length=20)
    relations: list[RelationIn] = Field(default_factory=list, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=30)
    wordbook_ids: list[int] = Field(default_factory=list, max_length=50)
    field_origins: dict[str, Origin] = Field(default_factory=dict)
    # 중복이 있어도 별도 단어로 저장
    force_separate: bool = False

    @field_validator("surface")
    @classmethod
    def _surface(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("일본어 표기를 입력해 주세요.")
        return v

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for t in v:
            t = t.strip()[:50]
            if t and t not in out:
                out.append(t)
        return out


class WordUpdate(WordBase):
    surface: str | None = Field(default=None, max_length=100)
    meanings: list[MeaningIn] | None = None
    extra_readings: list[str] | None = None
    examples: list[ExampleIn] | None = None
    relations: list[RelationIn] | None = None
    tags: list[str] | None = None


class MeaningOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    meaning: str
    note: str | None
    origin: str


class ExampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    sentence: str
    translation: str | None
    kind: str
    origin: str


class RelationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    relation_type: str
    target_text: str
    target_word_id: int | None
    note: str | None
    origin: str


class ConjugationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    form_type: str
    form: str
    reading: str | None
    origin: str


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    color: str | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    title: str


class ReviewOut(BaseModel):
    due: datetime | None = None
    last_review: datetime | None = None
    interval_days: float = 0
    stability: float | None = None
    difficulty: float | None = None
    last_rating: int | None = None
    reps: int = 0
    lapses: int = 0


class WordListItem(BaseModel):
    id: int
    surface: str
    lemma: str
    kanji: str | None
    hiragana: str | None
    katakana: str | None
    pos: str
    jlpt_level: str | None
    meanings: list[str]
    tags: list[TagOut]
    sources: list[SourceOut]
    favorite: bool
    status: str
    proficiency: float
    study_count: int
    correct_count: int
    wrong_count: int
    streak: int
    accuracy: float | None
    last_studied_at: datetime | None
    next_review: datetime | None
    created_at: datetime


class WordOut(WordListItem):
    verb_group: str | None
    adjective_type: str | None
    memo: str | None
    sense_group: int
    readings: list[str]
    meaning_details: list[MeaningOut]
    examples: list[ExampleOut]
    relations: list[RelationOut]
    conjugations: list[ConjugationOut]
    field_origins: dict
    user_edited: list
    extra: dict
    review: ReviewOut
    wordbook_ids: list[int]
    source_contexts: dict[int, str] = Field(default_factory=dict)  # 출처별 실제 사용 형태(예: 食べました)
    updated_at: datetime


class WordPage(BaseModel):
    items: list[WordListItem]
    total: int
    page: int
    page_size: int


class DuplicateCandidate(BaseModel):
    surface: str = Field(min_length=1, max_length=100)
    lemma: str | None = None
    hiragana: str | None = None
    pos: str | None = None
    meanings: list[str] = Field(default_factory=list)


class DuplicateMatch(BaseModel):
    word_id: int
    surface: str
    lemma: str
    hiragana: str | None
    pos: str
    meanings: list[str]
    match_type: str  # same_word / kana_variant / same_form_diff_pos / diff_reading / homophone
    score: float
    reason: str
    suggested_action: DuplicateAction


class DuplicateResult(BaseModel):
    is_duplicate: bool
    matches: list[DuplicateMatch]


class BulkAction(BaseModel):
    word_ids: list[int] = Field(min_length=1, max_length=2000)
    action: Literal["delete", "add_tags", "remove_tags", "set_favorite", "unset_favorite", "add_to_wordbook", "remove_from_wordbook"]
    tags: list[str] = Field(default_factory=list)
    wordbook_id: int | None = None
