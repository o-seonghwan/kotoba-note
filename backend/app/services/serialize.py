"""ORM → 응답 스키마 변환."""
from __future__ import annotations

from app.models import Word
from app.schemas.words import (
    ConjugationOut, ExampleOut, MeaningOut, RelationOut, ReviewOut, SourceOut, TagOut, WordListItem, WordOut,
)


def _accuracy(w: Word) -> float | None:
    total = (w.correct_count or 0) + (w.wrong_count or 0)
    return round(w.correct_count / total, 3) if total else None


def word_list_item(w: Word) -> WordListItem:
    rc = w.review_card
    return WordListItem(
        id=w.id, surface=w.surface, lemma=w.lemma, kanji=w.kanji, hiragana=w.hiragana, katakana=w.katakana,
        pos=w.pos or "", jlpt_level=w.jlpt_level, meanings=[m.meaning for m in w.meanings],
        tags=[TagOut.model_validate(t) for t in w.tags], sources=[SourceOut.model_validate(s) for s in w.sources],
        favorite=w.favorite, status=w.status, proficiency=w.proficiency, study_count=w.study_count,
        correct_count=w.correct_count, wrong_count=w.wrong_count, streak=w.streak, accuracy=_accuracy(w),
        last_studied_at=w.last_studied_at, next_review=rc.due if rc and rc.reps > 0 else None,
        created_at=w.created_at,
    )


def word_out(w: Word, wordbook_ids: list[int], source_contexts: dict[int, str] | None = None) -> WordOut:
    base = word_list_item(w).model_dump()
    rc = w.review_card
    review = ReviewOut(
        due=rc.due if rc and rc.reps > 0 else None, last_review=rc.last_review if rc else None,
        interval_days=rc.interval_days if rc else 0, stability=rc.stability if rc else None,
        difficulty=rc.difficulty if rc else None, last_rating=rc.last_rating if rc else None,
        reps=rc.reps if rc else 0, lapses=rc.lapses if rc else 0,
    )
    return WordOut(
        **base, verb_group=w.verb_group, adjective_type=w.adjective_type, memo=w.memo, sense_group=w.sense_group,
        readings=[r.reading for r in w.readings],
        meaning_details=[MeaningOut.model_validate(m) for m in w.meanings],
        examples=[ExampleOut.model_validate(e) for e in w.examples],
        relations=[RelationOut.model_validate(r) for r in w.relations],
        conjugations=[ConjugationOut.model_validate(c) for c in w.conjugations],
        field_origins=w.field_origins or {}, user_edited=w.user_edited or [], extra=w.extra or {},
        review=review, wordbook_ids=wordbook_ids, updated_at=w.updated_at, source_contexts=source_contexts or {},
    )
