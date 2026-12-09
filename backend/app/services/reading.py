"""AI 독해: 지문 생성(학습 중·자주 틀린 단어 우선), 형태소 토큰(후리가나·단어 연결), 문제 검증, 모르는 단어 저장.

지문·번역·문제는 AI가 만든다(AI가 꺼져 있으면 새 지문은 만들 수 없고, 저장된 지문은 계속 볼 수 있다).
후리가나·단어 연결은 형태소 분석(규칙)으로 만든다. 문제는 지문과 맞는지 검사해 통과한 것만 저장한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
from datetime import datetime

from sqlalchemy import case, select
from sqlalchemy.orm import Session, selectinload

from app.models import ReadingPassage, Source, Word, WordbookWord
from app.nlp import morph
from app.nlp.normalize import has_kanji, normalize_reading

log = logging.getLogger("kotoba.reading")
BLANK = "＿＿"
LEVELS = ("N5", "N4", "N3", "N2", "N1")
TOPICS = {"daily": "일상생활", "travel": "여행", "school": "학교", "work": "직장", "food": "음식",
          "hobby": "취미", "culture": "문화", "free": "자유"}
LENGTHS = {"short": 200, "medium": 400, "long": 700}
CONTENT_POS = {"noun", "verb", "i_adj", "na_adj", "adverb", "proper_noun", "pronoun", "interjection", "conjunction", "prenominal"}
MAX_WORDS = 15


class ReadingError(ValueError):
    pass


# ───────────────────────── 단어 고르기 ─────────────────────────

def pick_words(db: Session, *, count: int, wordbook_id: int | None = None, word_ids: list[int] | None = None,
               rng: random.Random | None = None) -> list[Word]:
    """학습 중·복습 필요·자주 틀린 단어를 먼저, 그다음 아직 안 본 단어."""
    if count <= 0:
        return []
    stmt = select(Word).options(selectinload(Word.meanings))
    if word_ids:
        return list(db.scalars(stmt.where(Word.id.in_(word_ids)).limit(MAX_WORDS)))
    if wordbook_id:
        stmt = stmt.join(WordbookWord, WordbookWord.word_id == Word.id).where(WordbookWord.wordbook_id == wordbook_id)
    prio = case((Word.status == "review_needed", 0), (Word.status == "learning", 1), (Word.status == "started", 2),
                (Word.status == "unlearned", 3), else_=4)
    rows = list(db.scalars(stmt.order_by(prio, Word.wrong_count.desc(), Word.proficiency.asc(), Word.id).limit(count * 3)))
    # 같은 우선순위 안에서는 조금 섞어 매번 같은 지문이 나오지 않게 한다
    rng = rng or random.Random()
    head = rows[: count * 2]
    rng.shuffle(head)
    head.sort(key=lambda w: {"review_needed": 0, "learning": 1, "started": 2, "unlearned": 3}.get(w.status, 4))
    return head[:count]


# ───────────────────────── 토큰·단어 연결 ─────────────────────────

def tokenize_body(body: str) -> list[dict]:
    """[{s: 표층, r: 읽기(한자가 있을 때만), l: 기본형, p: 품사}] — 줄바꿈은 {"s": "\\n"}."""
    out: list[dict] = []
    lines = body.split("\n")
    for i, line in enumerate(lines):
        if i:
            out.append({"s": "\n"})
        if not line:
            continue
        if not morph.available():
            out.append({"s": line})
            continue
        pos = 0
        for t in morph.tokenize(line):
            start = line.find(t.surface, pos)
            if start < 0:
                continue
            if start > pos:  # 분석기가 건너뛴 공백 등
                out.append({"s": line[pos:start]})
            pos = start + len(t.surface)
            tok = {"s": t.surface, "l": t.lemma, "p": t.pos}
            if has_kanji(t.surface) and t.reading:
                tok["r"] = t.reading
            out.append(tok)
        if pos < len(line):
            out.append({"s": line[pos:]})
    return out


def _word_index(db: Session) -> dict[str, list[Word]]:
    idx: dict[str, list[Word]] = {}
    for w in db.scalars(select(Word).options(selectinload(Word.meanings))):
        keys = {w.lemma, w.surface, w.kanji}
        if w.surface and not has_kanji(w.surface) and w.hiragana:
            keys.add(w.hiragana)
        for k in filter(None, keys):
            idx.setdefault(k, []).append(w)
    return idx


def _match(idx: dict[str, list[Word]], tok: dict) -> Word | None:
    if tok.get("p") not in CONTENT_POS:
        return None
    for key in (tok.get("l"), tok.get("s")):
        cands = idx.get(key or "")
        if cands:
            same_pos = [w for w in cands if w.pos == tok.get("p")]
            return (same_pos or cands)[0]
    return None


def link_tokens(db: Session, tokens: list[dict]) -> tuple[list[dict], dict[int, dict]]:
    """토큰에 지금 단어장 단어를 연결한다(보는 시점 기준 — 나중에 추가한 단어도 강조된다)."""
    idx = _word_index(db)
    words: dict[int, dict] = {}
    out = []
    for tok in tokens:
        t = dict(tok)
        w = _match(idx, t)
        if w:
            t["w"] = w.id
            words.setdefault(w.id, {"id": w.id, "surface": w.surface, "hiragana": w.hiragana, "status": w.status,
                                    "meanings": [m.meaning for m in w.meanings][:3]})
        out.append(t)
    return out, words


# ───────────────────────── 문제 검증 ─────────────────────────

def _valid_comprehension(items) -> list[dict]:
    out = []
    for q in items:
        choices = [c for c in q.choices_ko if c]
        if len(choices) != 4 or len(set(choices)) != 4 or not (0 <= q.answer_index < 4) or not q.question_ko.strip():
            continue
        out.append({"question": q.question_ko.strip()[:300], "choices": choices, "answer": q.answer_index,
                    "explanation": q.explanation_ko.strip()[:500]})
    return out[:5]


def _valid_cloze(items, body: str) -> list[dict]:
    """문장이 지문에 그대로 있고, 정답이 그 문장에 한 번 있고, 보기 4개 안에 정답이 있어야 한다."""
    out = []
    for q in items:
        s, a = q.sentence.strip(), q.answer.strip()
        choices = [c.strip() for c in q.choices if c.strip()]
        if not s or not a or s not in body or s.count(a) != 1:
            continue
        if len(choices) != 4 or len(set(choices)) != 4 or a not in choices:
            continue
        out.append({"sentence": s.replace(a, BLANK, 1), "answer": choices.index(a), "choices": choices,
                    "explanation": q.explanation_ko.strip()[:500]})
    return out[:4]


def _used(body_tokens: list[dict], body: str, words: list[Word]) -> list[int]:
    lemmas = {t.get("l") for t in body_tokens} | {t.get("s") for t in body_tokens}
    used = []
    for w in words:
        keys = {x for x in (w.lemma, w.surface, w.kanji, w.hiragana) if x}
        if keys & lemmas or any(k in body for k in (w.lemma, w.surface) if k and len(k) >= 2):
            used.append(w.id)
    return used


# ───────────────────────── 생성 ─────────────────────────

def generate(db: Session, *, level: str, length: str, topic: str, word_count: int, wordbook_id: int | None,
             word_ids: list[int] | None) -> tuple[ReadingPassage, dict]:
    from app.ai.prompts import READING_PROMPT, READING_SYSTEM
    from app.ai.reading_schema import PROMPT_VERSION, ReadingGen
    from app.ai.service import generate as ai_generate

    words = pick_words(db, count=min(word_count, MAX_WORDS), wordbook_id=wordbook_id, word_ids=word_ids)
    req = {"level": level, "length_chars": LENGTHS[length], "topic": TOPICS.get(topic, "자유") if topic != "free" else "free",
           "words": [{"word": w.lemma or w.surface, "reading": w.hiragana, "meaning_ko": (w.meanings[0].meaning if w.meanings else None)}
                     for w in words]}
    payload = json.dumps(req, ensure_ascii=False)
    # 같은 조건이라도 매번 새 지문을 원하므로 캐시는 쓰지 않는다
    gen, _ = ai_generate(db, task="reading", system=READING_SYSTEM, prompt=READING_PROMPT + payload,
                         response_model=ReadingGen, use_cache=False,
                         cache_payload=f"{PROMPT_VERSION}:{hashlib.sha256(payload.encode()).hexdigest()}")
    body = gen.body.strip().replace("\r\n", "\n")
    if len(body) < 20:
        raise ReadingError("AI가 만든 지문이 너무 짧습니다. 다시 시도해 주세요.")
    tokens = tokenize_body(body)
    used = _used(tokens, body, words)
    gloss = {}
    for g in gen.glossary:
        if g.word and g.meaning_ko and (g.word in body or any(t.get("l") == g.word for t in tokens)):
            gloss[g.word] = {"reading": normalize_reading(g.reading) if g.reading else "", "meaning": g.meaning_ko}
    questions = {"comprehension": _valid_comprehension(gen.comprehension), "cloze": _valid_cloze(gen.cloze, body),
                 "glossary": gloss}
    p = ReadingPassage(title=gen.title or "독해 지문", level=level, topic=topic, body=body,
                       translation=gen.translation_ko.strip() or None, furigana=tokens, questions=questions, word_ids=used)
    db.add(p)
    db.flush()
    report = {"requested": len(words), "used": len(used),
              "dropped_questions": (len(gen.comprehension) - len(questions["comprehension"]))
              + (len(gen.cloze) - len(questions["cloze"]))}
    return p, report


# ───────────────────────── 보기·저장 ─────────────────────────

def view(db: Session, p: ReadingPassage) -> dict:
    tokens, words = link_tokens(db, p.furigana or [])
    q = p.questions if isinstance(p.questions, dict) else {}
    return {"id": p.id, "title": p.title, "level": p.level, "topic": p.topic, "topic_label": TOPICS.get(p.topic, p.topic),
            "body": p.body, "translation": p.translation, "tokens": tokens, "words": words,
            "target_word_ids": p.word_ids or [], "glossary": q.get("glossary", {}),
            "comprehension": q.get("comprehension", []), "cloze": q.get("cloze", []),
            "created_at": p.created_at, "last_read_at": p.last_read_at}


def summary(p: ReadingPassage) -> dict:
    return {"id": p.id, "title": p.title, "level": p.level, "topic": p.topic, "topic_label": TOPICS.get(p.topic, p.topic),
            "chars": len(p.body or ""), "word_count": len(p.word_ids or []), "created_at": p.created_at,
            "last_read_at": p.last_read_at, "preview": (p.body or "")[:60]}


def _reading_source(db: Session, p: ReadingPassage) -> Source:
    title = f"독해 · {p.title}"[:300]
    src = db.scalar(select(Source).where(Source.kind == "reading", Source.title == title))
    if not src:
        src = Source(kind="reading", title=title, detail=f"reading:{p.id}")
        db.add(src)
        db.flush()
    return src


def save_word(db: Session, p: ReadingPassage, *, lemma: str, reading: str | None, pos: str | None,
              meaning: str | None, meaning_origin: str, context: str | None) -> tuple[Word, bool]:
    """지문의 모르는 단어를 단어장에 저장. 이미 있으면 (기존 단어, False) — 기존 단어는 바꾸지 않고 출처만 잇는다."""
    from app.schemas.words import MeaningIn, WordCreate
    from app.services import words as wsvc

    src = _reading_source(db, p)
    data = WordCreate(surface=lemma, lemma=lemma, hiragana=reading or None, pos=pos or None,
                      meanings=[MeaningIn(meaning=meaning, origin=meaning_origin)] if meaning else [],
                      field_origins={"meaning": meaning_origin} if meaning else {})
    try:
        w = wsvc.create_word(db, data, source=src, source_context=context)
        return w, True
    except wsvc.DuplicateWordError as e:
        strong = next((m for m in e.matches if m.match_type in ("same_word", "kana_variant")), None)
        if not strong:
            raise
        wsvc.link_source(db, strong.word, src, context)
        db.flush()
        return strong.word, False


def touch(p: ReadingPassage) -> None:
    p.last_read_at = datetime.now()
