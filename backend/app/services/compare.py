"""비슷한 단어 비교: AI 설명 + 규칙 검사, 단어장에서 비교할 단어 추천.

- 사용 빈도는 질적 설명만 허용한다. 응답에 숫자·퍼센트·순위가 섞이면 그 문장을 지운다(빈도 수치를 지어내지 않음).
- 예문은 그 단어가 실제로 들어 있는 것만, 퀴즈는 정답이 비교한 단어 중 하나이고 빈칸이 있는 것만 남긴다.
"""
from __future__ import annotations

import hashlib
import json
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import AICache, QuizResult, Word, WordMeaning
from app.nlp import morph

BLANK = "＿＿"
TASK = "compare"
NO_FREQ = "빈도에 대해 확인된 정보가 없습니다."
# 스펙에 예시로 나온 비교 묶음 (단어장과 상관없이 고를 수 있는 예시)
PRESETS = [["見る", "観る", "診る"], ["聞く", "聴く"], ["会う", "合う", "遭う"], ["暑い", "熱い", "厚い"],
           ["速い", "早い"], ["知る", "分かる"]]
_NUMERIC = re.compile(r"[0-9０-９%％]|순위|위권|퍼센트|프로|割|位")
_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s*")


def qualitative(text: str) -> str:
    """숫자·퍼센트·순위가 들어간 문장을 지운다."""
    text = (text or "").strip()
    if not text:
        return NO_FREQ
    kept = [s for s in _SENT_SPLIT.split(text) if s.strip() and not _NUMERIC.search(s)]
    return " ".join(kept).strip() or NO_FREQ


def _contains(sentence: str, word: str) -> bool:
    if word in sentence:
        return True
    if morph.available():
        try:
            return any(t.lemma == word for t in morph.tokenize(sentence))
        except Exception:  # pragma: no cover
            return False
    return False


def clean(raw: dict, words: list[str]) -> dict:
    """AI 응답(dict)을 검사해 화면용으로. 캐시에서 다시 읽을 때도 같은 검사를 거친다."""
    by_word = {}
    for w in raw.get("words", []):
        if w.get("word") in words and w["word"] not in by_word:
            by_word[w["word"]] = {**w, "frequency_note_ko": qualitative(w.get("frequency_note_ko", ""))}
    examples = [e for e in raw.get("examples", [])
                if e.get("word") in words and e.get("sentence") and _contains(e["sentence"], e["word"])]
    quiz = []
    for q in raw.get("quiz", []):
        s, a = (q.get("sentence") or "").strip(), q.get("answer")
        if a in words and s.count(BLANK) == 1 and a not in s:
            quiz.append({"sentence": s, "choices": words, "answer": words.index(a),
                         "translation": q.get("translation_ko", ""), "explanation": q.get("explanation_ko", "")})
    return {"words": [by_word[w] for w in words if w in by_word], "difference": raw.get("difference_ko", ""),
            "examples": examples, "mistakes": raw.get("mistakes_ko", []), "quiz": quiz[:5]}


def _normalize_words(words: list[str]) -> list[str]:
    out: list[str] = []
    for w in words:
        w = (w or "").strip()
        if w and w not in out:
            out.append(w[:30])
    return out


def _known(db: Session, words: list[str]) -> dict[str, Word]:
    rows = db.scalars(select(Word).where((Word.surface.in_(words)) | (Word.lemma.in_(words)))
                      .options(selectinload(Word.meanings))).all()
    out = {}
    for w in rows:
        for k in (w.surface, w.lemma):
            if k in words and k not in out:
                out[k] = w
    return out


def compare(db: Session, words: list[str]) -> dict:
    from app.ai.compare_schema import PROMPT_VERSION, CompareResult
    from app.ai.prompts import COMPARE_PROMPT, COMPARE_SYSTEM
    from app.ai.service import generate

    words = _normalize_words(words)
    if not 2 <= len(words) <= 4:
        raise ValueError("비교할 단어를 2~4개 골라 주세요.")
    known = _known(db, words)
    # 순서와 상관없이 같은 묶음이면 캐시를 다시 쓴다
    key_words = sorted(words)
    req = {"words": [{"word": w, "my_meanings_ko": [m.meaning for m in known[w].meanings][:3] if w in known else []}
                     for w in key_words]}
    payload = json.dumps(req, ensure_ascii=False)
    cache_payload = f"{PROMPT_VERSION}:{hashlib.sha256(payload.encode()).hexdigest()}"
    result, cached = generate(db, task=TASK, system=COMPARE_SYSTEM, prompt=COMPARE_PROMPT + payload,
                              response_model=CompareResult, cache_payload=cache_payload)
    _remember_words(db, cache_payload, key_words)
    out = clean(result.model_dump(), words)
    if len(out["words"]) < 2:
        from app.ai.errors import AIError
        raise AIError("AI 응답에서 단어 설명을 찾지 못했습니다. 다시 시도해 주세요.")
    out["cached"] = cached
    out["input"] = words
    out["in_wordbook"] = {w: known[w].id for w in words if w in known}
    return out


def _remember_words(db: Session, cache_payload: str, words: list[str]) -> None:
    """비교 기록을 다시 열 수 있게, 캐시 행의 note 에 입력 단어 묶음을 적어 둔다."""
    from app.ai.service import cache_key, get_provider
    row = db.scalar(select(AICache).where(AICache.cache_key == cache_key(TASK, get_provider().model, cache_payload)))
    if row is not None and not row.note:
        row.note = json.dumps({"words": words}, ensure_ascii=False)


def _note_words(r: AICache) -> list[str]:
    try:
        ws = json.loads(r.note or "{}").get("words", [])
    except (ValueError, AttributeError):
        return []
    return [w for w in ws if isinstance(w, str)]


def history(db: Session, limit: int = 20) -> list[dict]:
    """이전에 비교한 묶음 (AI 캐시에 남은 것). 캐시를 지우면 함께 사라진다."""
    rows = db.scalars(select(AICache).where(AICache.task == TASK, AICache.note.is_not(None))
                      .order_by(AICache.created_at.desc(), AICache.id.desc()).limit(limit)).all()
    out = []
    for r in rows:
        ws = _note_words(r)
        if len(ws) >= 2:
            out.append({"words": ws, "created_at": r.created_at})
    return out


def from_history(db: Session, words: list[str]) -> dict | None:
    words = _normalize_words(words)
    key = sorted(words)
    for r in db.scalars(select(AICache).where(AICache.task == TASK, AICache.note.is_not(None)).order_by(AICache.id.desc())):
        if sorted(_note_words(r)) == key:
            return {**clean(r.response, words), "cached": True, "input": words,
                    "in_wordbook": {w: x.id for w, x in _known(db, words).items()}}
    return None


def suggestions(db: Session, limit: int = 12) -> dict:
    """단어장에서 비교할 만한 묶음: 읽기가 같은 단어, 같은 뜻으로 등록한 단어, 퀴즈에서 헷갈린 단어."""
    groups: list[dict] = []
    seen: set[tuple] = set()

    def add(words: list[str], reason: str):
        words = _normalize_words(words)[:4]
        key = tuple(sorted(words))
        if len(words) >= 2 and key not in seen:
            seen.add(key)
            groups.append({"words": words, "reason": reason})

    # 1) 퀴즈에서 고른 오답과 정답 (뜻→단어 객관식)
    rows = db.execute(select(Word.surface, QuizResult.user_answer, func.count())
                      .join(Word, Word.id == QuizResult.word_id)
                      .where(QuizResult.is_correct.is_(False), QuizResult.question_type.in_(("mc_word", "mc_kanji", "cloze_mc")))
                      .group_by(Word.surface, QuizResult.user_answer).order_by(func.count().desc()).limit(limit)).all()
    for surface, picked, _n in rows:
        if picked and picked != surface:
            add([surface, picked], "퀴즈에서 헷갈린 단어")
    # 2) 읽기가 같은데 표기가 다른 단어
    reads = db.execute(select(Word.reading_norm).where(Word.reading_norm != "")
                       .group_by(Word.reading_norm).having(func.count(func.distinct(Word.surface)) >= 2).limit(limit)).scalars().all()
    for rn in reads:
        ws = db.scalars(select(Word.surface).where(Word.reading_norm == rn).distinct().limit(4)).all()
        add(list(ws), f"읽기가 같음 ({rn})")
    # 3) 같은 뜻으로 등록한 다른 단어
    mrows = db.execute(select(WordMeaning.meaning).group_by(WordMeaning.meaning)
                       .having(func.count(func.distinct(WordMeaning.word_id)) >= 2).limit(limit)).scalars().all()
    for m in mrows:
        ws = db.scalars(select(Word.surface).join(WordMeaning, WordMeaning.word_id == Word.id)
                        .where(WordMeaning.meaning == m).distinct().limit(4)).all()
        add(list(ws), f"같은 뜻으로 등록 ('{m}')")
    return {"from_wordbook": groups[:limit], "presets": [{"words": p, "reason": "예시"} for p in PRESETS]}
