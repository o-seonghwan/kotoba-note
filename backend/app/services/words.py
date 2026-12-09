"""단어 저장·수정·삭제·조회 로직."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ReviewCard, Source, Tag, Word, WordbookWord, WordExample, WordMeaning, WordReading,
    WordRelation, WordSource, WordTag,
)
from app.nlp.normalize import (
    hira_to_kata, is_kana_only, is_katakana_only, kata_to_hira, normalize_meaning,
    normalize_reading, normalize_term, squash_spaces,
)
from app.nlp.pos import normalize_pos
from app.schemas.words import WordCreate, WordUpdate
from app.services.duplicate import Candidate, Match, find_duplicates
from app.services import stats_log

# 사용자 수정 여부를 추적하는 스칼라 필드
SCALAR_FIELDS = ("surface", "lemma", "kanji", "hiragana", "katakana", "pos", "jlpt_level",
                 "verb_group", "adjective_type", "memo")


class DuplicateWordError(Exception):
    def __init__(self, matches: list[Match]):
        self.matches = matches
        super().__init__("이미 비슷한 단어가 단어장에 있습니다.")


class NotFoundError(Exception):
    pass


# ───────────────────────── 공통 헬퍼 ─────────────────────────

def get_or_create_tag(db: Session, name: str) -> Tag:
    name = squash_spaces(name)[:50]
    tag = db.scalar(select(Tag).where(Tag.name == name))
    if not tag:
        tag = Tag(name=name)
        db.add(tag)
        db.flush()
    return tag


def get_manual_source(db: Session) -> Source:
    src = db.scalar(select(Source).where(Source.kind == "manual", Source.title == "직접 추가"))
    if not src:
        src = Source(kind="manual", title="직접 추가")
        db.add(src)
        db.flush()
    return src


def link_source(db: Session, word: Word, source: Source, context: str | None = None) -> bool:
    exists = db.get(WordSource, (word.id, source.id))
    if exists:
        return False
    db.add(WordSource(word_id=word.id, source_id=source.id, context=(context or None) and context[:500]))
    return True


def _derive_readings(surface: str, lemma: str, hiragana: str | None, katakana: str | None):
    """가나만으로 된 표기는 읽기를 자동으로 채운다 (규칙 기반)."""
    if not hiragana and is_kana_only(lemma):
        hiragana = kata_to_hira(normalize_term(lemma))
    if not katakana and is_katakana_only(surface):
        katakana = normalize_term(surface)
    if hiragana and not katakana and is_katakana_only(lemma):
        katakana = hira_to_kata(hiragana)
    return hiragana, katakana


def _apply_identity(word: Word) -> None:
    word.lemma_norm = normalize_term(word.lemma or word.surface)
    word.reading_norm = normalize_reading(word.hiragana) if word.hiragana else ""


def _next_sense_group(db: Session, word: Word) -> int:
    current = db.scalar(
        select(func.max(Word.sense_group)).where(
            Word.lemma_norm == word.lemma_norm, Word.reading_norm == word.reading_norm, Word.pos == word.pos
        )
    )
    return 0 if current is None else current + 1


def add_meanings(word: Word, meanings, origin_default: str = "user") -> int:
    """기존 뜻과 겹치지 않는 뜻만 추가한다. 추가한 개수를 돌려준다."""
    existing = {normalize_meaning(m.meaning) for m in word.meanings}
    added = 0
    pos = len(word.meanings)
    for m in meanings:
        text = m.meaning if hasattr(m, "meaning") else str(m)
        text = squash_spaces(text)[:300]
        key = normalize_meaning(text)
        if not key or key in existing:
            continue
        word.meanings.append(WordMeaning(
            meaning=text, note=getattr(m, "note", None), position=pos,
            origin=getattr(m, "origin", origin_default),
        ))
        existing.add(key)
        pos += 1
        added += 1
    return added


def _set_readings(word: Word, extra: list[str]) -> None:
    values: list[str] = []
    for r in ([word.hiragana] if word.hiragana else []) + list(extra):
        r = normalize_reading(r)
        if r and r not in values:
            values.append(r)
    keep = {r.reading: r for r in word.readings}
    word.readings = [keep.get(r) or WordReading(reading=r) for r in values]
    for i, r in enumerate(word.readings):
        r.position = i


# ───────────────────────── 생성 ─────────────────────────

def create_word(db: Session, data: WordCreate, source: Source | None = None,
                source_context: str | None = None, record_stats: bool = True) -> Word:
    surface = squash_spaces(data.surface)
    lemma = squash_spaces(data.lemma) if data.lemma else surface
    hiragana = kata_to_hira(normalize_term(data.hiragana)) if data.hiragana else None
    hiragana, katakana = _derive_readings(surface, lemma, hiragana, data.katakana)
    pos = normalize_pos(data.pos)

    cand = Candidate(surface=surface, lemma=lemma, hiragana=hiragana, pos=pos,
                     meanings=[m.meaning for m in data.meanings])
    matches = find_duplicates(db, cand)
    blocking = [m for m in matches if m.match_type in ("same_word", "kana_variant")]
    if blocking and not data.force_separate:
        raise DuplicateWordError(matches)

    origins = {k: v for k, v in data.field_origins.items()}
    word = Word(
        surface=surface, lemma=lemma, kanji=data.kanji or (surface if not is_kana_only(surface) else None),
        hiragana=hiragana, katakana=katakana, pos=pos, jlpt_level=data.jlpt_level,
        verb_group=data.verb_group, adjective_type=data.adjective_type,
        memo=data.memo, favorite=bool(data.favorite), field_origins=origins, user_edited=[], extra={},
    )
    _apply_identity(word)
    word.sense_group = _next_sense_group(db, word)
    db.add(word)
    add_meanings(word, data.meanings)
    _set_readings(word, data.extra_readings)
    for ex in data.examples:
        word.examples.append(WordExample(sentence=ex.sentence.strip(), translation=ex.translation, kind=ex.kind, origin=ex.origin))
    _replace_relations(db, word, data.relations)
    word.tags = [get_or_create_tag(db, t) for t in data.tags]
    db.flush()
    for wb_id in set(data.wordbook_ids):
        db.add(WordbookWord(wordbook_id=wb_id, word_id=word.id))
    link_source(db, word, source or get_manual_source(db), source_context)
    if record_stats:
        stats_log.add_words(db, 1)
    db.flush()
    return word


def _replace_relations(db: Session, word: Word, relations) -> None:
    seen: set[tuple[str, str]] = set()
    new: list[WordRelation] = []
    for r in relations:
        key = (r.relation_type, squash_spaces(r.target_text))
        if key in seen:
            continue
        seen.add(key)
        target = db.scalar(select(Word.id).where(Word.lemma_norm == normalize_term(r.target_text)).limit(1))
        new.append(WordRelation(relation_type=r.relation_type, target_text=key[1], target_word_id=target,
                                note=r.note, origin=r.origin))
    word.relations = new


# ───────────────────────── 수정 ─────────────────────────

def update_word(db: Session, word: Word, data: WordUpdate, edited_by: str = "user") -> Word:
    """edited_by='user' 이면 바뀐 필드를 user_edited 에 기록해 이후 AI 보완이 덮어쓰지 않게 한다."""
    payload = data.model_dump(exclude_unset=True)
    edited = set(word.user_edited or [])
    origins = dict(word.field_origins or {})

    for field in SCALAR_FIELDS:
        if field not in payload:
            continue
        value = payload[field]
        if field == "surface":
            if not value:
                raise ValueError("일본어 표기는 비울 수 없습니다.")
            value = squash_spaces(value)
        elif field == "lemma":
            value = squash_spaces(value) if value else word.surface
        elif field == "hiragana" and value:
            value = kata_to_hira(normalize_term(value))
        elif field == "pos":
            value = normalize_pos(value)
        if getattr(word, field) != value:
            setattr(word, field, value)
            if edited_by == "user":
                edited.add(field)
                origins[field] = "user"
    if "favorite" in payload and payload["favorite"] is not None:
        word.favorite = payload["favorite"]

    if "meanings" in payload and data.meanings is not None:
        # 전체 교체: 같은 뜻은 기존 행(id·출처)을 유지
        by_key = {normalize_meaning(m.meaning): m for m in word.meanings}
        new_list: list[WordMeaning] = []
        for i, m in enumerate(data.meanings):
            key = normalize_meaning(m.meaning)
            if not key or any(normalize_meaning(x.meaning) == key for x in new_list):
                continue
            row = by_key.get(key) or WordMeaning(meaning=squash_spaces(m.meaning), origin=m.origin)
            row.note = m.note
            row.position = i
            new_list.append(row)
        if [m.meaning for m in new_list] != [m.meaning for m in word.meanings] and edited_by == "user":
            edited.add("meanings")
        word.meanings = new_list
    if data.extra_readings is not None or "hiragana" in payload:
        extras = data.extra_readings if data.extra_readings is not None else [r.reading for r in word.readings[1:]]
        _set_readings(word, extras)
    if data.examples is not None:
        word.examples = [WordExample(sentence=e.sentence.strip(), translation=e.translation, kind=e.kind, origin=e.origin)
                         for e in data.examples]
        if edited_by == "user":
            edited.add("examples")
    if data.relations is not None:
        _replace_relations(db, word, data.relations)
        if edited_by == "user":
            edited.add("relations")
    if data.tags is not None:
        word.tags = [get_or_create_tag(db, t) for t in dict.fromkeys(t.strip() for t in data.tags) if t]

    word.user_edited = sorted(edited)
    word.field_origins = origins
    _apply_identity(word)
    # 정체성(기본형·읽기·품사)이 다른 단어와 충돌하면 sense_group 재배정
    clash = db.scalar(select(Word.id).where(
        Word.lemma_norm == word.lemma_norm, Word.reading_norm == word.reading_norm,
        Word.pos == word.pos, Word.sense_group == word.sense_group, Word.id != word.id))
    if clash:
        word.sense_group = _next_sense_group(db, word)
    word.updated_at = datetime.now()
    db.flush()
    return word


# ───────────────────────── 조회 ─────────────────────────

def load_options():
    return (
        selectinload(Word.meanings), selectinload(Word.tags), selectinload(Word.sources),
        selectinload(Word.review_card),
    )


def get_word(db: Session, word_id: int, full: bool = False) -> Word:
    opts = list(load_options())
    if full:
        opts += [selectinload(Word.readings), selectinload(Word.examples), selectinload(Word.relations),
                 selectinload(Word.conjugations)]
    word = db.scalar(select(Word).where(Word.id == word_id).options(*opts))
    if not word:
        raise NotFoundError(f"단어(ID {word_id})를 찾을 수 없습니다.")
    return word


def accuracy_expr():
    total = Word.correct_count + Word.wrong_count
    return case((total > 0, Word.correct_count * 1.0 / total), else_=None)


SORTS = {
    "recent": lambda: [Word.created_at.desc(), Word.id.desc()],
    "gojuon": lambda: [func.coalesce(Word.reading_norm, Word.lemma_norm).asc(), Word.id.asc()],
    "proficiency": lambda: [Word.proficiency.desc(), Word.id.desc()],
    "proficiency_asc": lambda: [Word.proficiency.asc(), Word.id.asc()],
    "accuracy": lambda: [accuracy_expr().desc().nulls_last(), Word.id.desc()],
    "accuracy_asc": lambda: [accuracy_expr().asc().nulls_last(), Word.id.desc()],
    "wrong": lambda: [Word.wrong_count.desc(), Word.id.desc()],
    "due": lambda: [ReviewCard.due.asc().nulls_last(), Word.id.asc()],
}


def list_words(db: Session, *, q: str | None = None, search_in: str = "all", jlpt: list[str] | None = None,
               pos: list[str] | None = None, source_id: int | None = None, source_kind: str | None = None,
               tag_ids: list[int] | None = None, status: list[str] | None = None, favorite: bool | None = None,
               due_only: bool = False, wordbook_id: int | None = None, song_id: int | None = None,
               sort: str = "recent", page: int = 1, page_size: int = 50, ids_only: bool = False):
    stmt = select(Word).outerjoin(ReviewCard, ReviewCard.word_id == Word.id)

    if q:
        raw = q.strip()
        term = normalize_term(raw)
        reading = normalize_reading(raw)
        like = lambda s: f"%{s}%"  # noqa: E731  — 바인딩 파라미터로 전달되어 SQL 인젝션 안전
        conds = []
        if search_in in ("all", "japanese"):
            conds += [Word.surface.like(like(term)), Word.kanji.like(like(term)), Word.katakana.like(like(raw))]
        if search_in in ("all", "reading"):
            conds += [Word.reading_norm.like(like(reading)),
                      Word.id.in_(select(WordReading.word_id).where(WordReading.reading.like(like(reading))))]
        if search_in in ("all", "lemma"):
            conds += [Word.lemma_norm.like(like(term))]
        if search_in in ("all", "meaning"):
            conds += [Word.id.in_(select(WordMeaning.word_id).where(WordMeaning.meaning.like(like(raw))))]
        if conds:
            stmt = stmt.where(or_(*conds))
    if jlpt:
        levels = [j for j in jlpt if j != "none"]
        c = [Word.jlpt_level.in_(levels)] if levels else []
        if "none" in jlpt:
            c.append(Word.jlpt_level.is_(None))
        stmt = stmt.where(or_(*c))
    if pos:
        stmt = stmt.where(Word.pos.in_(pos))
    if source_id:
        stmt = stmt.where(Word.id.in_(select(WordSource.word_id).where(WordSource.source_id == source_id)))
    if source_kind:
        stmt = stmt.where(Word.id.in_(
            select(WordSource.word_id).join(Source, Source.id == WordSource.source_id).where(Source.kind == source_kind)))
    if tag_ids:
        stmt = stmt.where(Word.id.in_(select(WordTag.word_id).where(WordTag.tag_id.in_(tag_ids))))
    if status:
        stmt = stmt.where(Word.status.in_(status))
    if favorite is not None:
        stmt = stmt.where(Word.favorite.is_(favorite))
    if due_only:
        stmt = stmt.where(ReviewCard.due.is_not(None), ReviewCard.due <= datetime.now(), ReviewCard.reps > 0)
    if wordbook_id:
        stmt = stmt.where(Word.id.in_(select(WordbookWord.word_id).where(WordbookWord.wordbook_id == wordbook_id)))
    if song_id:
        from app.models import SongWord
        stmt = stmt.where(Word.id.in_(select(SongWord.word_id).where(SongWord.song_id == song_id)))

    if ids_only:
        return list(db.scalars(stmt.with_only_columns(Word.id)).all())

    total = db.scalar(select(func.count()).select_from(stmt.with_only_columns(Word.id).subquery())) or 0
    order = SORTS.get(sort, SORTS["recent"])()
    rows = db.scalars(
        stmt.options(*load_options()).order_by(*order).offset((page - 1) * page_size).limit(page_size)
    ).unique().all()
    return rows, total


def delete_words(db: Session, ids: list[int]) -> int:
    result = db.execute(delete(Word).where(Word.id.in_(ids)))
    return result.rowcount or 0


# ───────────────────────── 중복 병합 ─────────────────────────

MERGEABLE_FIELDS = ("kanji", "hiragana", "katakana", "pos", "jlpt_level", "verb_group", "adjective_type")


def merge_into(db: Session, word: Word, data: WordCreate, action: str, source: Source | None = None,
               source_context: str | None = None, overwrite_user_edits: bool = False) -> dict:
    """중복 발견 시 사용자가 고른 처리 방식을 기존 단어에 적용한다.

    - keep_existing  : 아무것도 바꾸지 않음
    - add_meaning    : 새 뜻·예문만 추가 (+ 출처 연결)
    - update_existing: 비어 있거나 AI가 채운 필드를 새 값으로 갱신. 사용자가 수정한 필드는
                       overwrite_user_edits=True(명시적 동의)일 때만 덮어씀
    - add_source     : 출처만 연결
    """
    result = {"word_id": word.id, "action": action, "added_meanings": 0, "updated_fields": [], "skipped_user_fields": []}
    if action == "keep_existing":
        return result
    src = source or get_manual_source(db)
    if action in ("add_meaning", "update_existing"):
        result["added_meanings"] = add_meanings(word, data.meanings)
        existing_ex = {e.sentence.strip() for e in word.examples}
        for ex in data.examples:
            if ex.sentence.strip() not in existing_ex:
                word.examples.append(WordExample(sentence=ex.sentence.strip(), translation=ex.translation, kind=ex.kind, origin=ex.origin))
        for t in data.tags:
            tag = get_or_create_tag(db, t)
            if tag not in word.tags:
                word.tags.append(tag)
    if action == "update_existing":
        origins = dict(word.field_origins or {})
        edited = set(word.user_edited or [])
        for field in MERGEABLE_FIELDS:
            new = getattr(data, field)
            if field == "pos":
                new = normalize_pos(new) or None
            if field == "hiragana" and new:
                new = kata_to_hira(normalize_term(new))
            if not new or getattr(word, field) == new:
                continue
            if field in edited and not overwrite_user_edits:
                result["skipped_user_fields"].append(field)
                continue
            setattr(word, field, new)
            origins[field] = data.field_origins.get(field, "user")
            result["updated_fields"].append(field)
        word.field_origins = origins
        _apply_identity(word)
        clash = db.scalar(select(Word.id).where(
            Word.lemma_norm == word.lemma_norm, Word.reading_norm == word.reading_norm,
            Word.pos == word.pos, Word.sense_group == word.sense_group, Word.id != word.id))
        if clash:
            word.sense_group = _next_sense_group(db, word)
        if word.hiragana:
            _set_readings(word, [r.reading for r in word.readings])
    db.flush()
    result["source_linked"] = link_source(db, word, src, source_context)
    word.updated_at = datetime.now()
    db.flush()
    return result
