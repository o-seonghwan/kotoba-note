"""예문 빈칸 채우기 문장 만들기.

1) 단어장에 저장된 예문(규칙): 형태소 분석으로 문장 속 그 단어(활용된 형태 포함)를 찾아 빈칸으로 만든다.
2) (선택) AI 생성 문장: Gemini가 문장을 만들고 → 규칙 검사(정답 표기가 문장에 있는지, 그 표기의 기본형이 단어와 같은지)
   → AI 검증(빈칸에 정답이 문맥상 자연스럽고 유일한지) 를 모두 통과한 문장만 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy.orm import Session

from app.models import Word
from app.nlp import morph
from app.nlp.normalize import normalize_reading

log = logging.getLogger("kotoba.cloze")
BLANK = "＿＿"
MAX_AI_WORDS = 15


def _matches(word: Word, lemma: str, reading: str) -> bool:
    targets = {x for x in (word.lemma, word.surface, word.kanji) if x}
    if lemma in targets:
        return True
    return bool(word.hiragana) and lemma == word.hiragana


def blank_in_sentence(word: Word, sentence: str) -> dict | None:
    """문장 속 단어 자리를 빈칸으로. 찾지 못하면 None."""
    if morph.available():
        try:
            toks = morph.tokenize(sentence)
        except Exception:  # pragma: no cover
            toks = []
        pos = 0
        for t in toks:
            start = sentence.find(t.surface, pos)
            if start < 0:
                continue
            pos = start + len(t.surface)
            if t.pos != "symbol" and _matches(word, t.lemma, t.reading):
                return {"blank": sentence[:start] + BLANK + sentence[pos:], "answer": t.surface,
                        "answer_reading": t.reading, "sentence": sentence}
    # 형태소로 못 찾으면 표기 그대로 검색 (가나 표현·관용구 등)
    for c in sorted({x for x in (word.surface, word.lemma, word.kanji, word.hiragana) if x}, key=len, reverse=True):
        i = sentence.find(c)
        if i >= 0:
            return {"blank": sentence[:i] + BLANK + sentence[i + len(c):], "answer": c,
                    "answer_reading": normalize_reading(word.hiragana) if c in (word.surface, word.lemma) and word.hiragana else c,
                    "sentence": sentence}
    return None


def from_examples(word: Word) -> dict | None:
    for ex in word.examples:
        b = blank_in_sentence(word, ex.sentence)
        if b:
            return {**b, "translation": ex.translation, "hint": None, "source": "example"}
    return None


def _rule_check(word: Word, sentence: str, answer: str) -> dict | None:
    """AI 문장 규칙 검사: 정답 표기가 문장에 정확히 한 번 있고, 그 자리가 이 단어여야 한다."""
    if not sentence or not answer or sentence.count(answer) != 1:
        return None
    b = blank_in_sentence(word, sentence)
    if not b:
        return None
    # 형태소로 찾은 자리가 AI가 말한 정답 자리와 겹쳐야 한다
    i = sentence.find(answer)
    j = sentence.find(b["answer"])
    if not (i <= j < i + len(answer) or j <= i < j + len(b["answer"])):
        return None
    return b


def generate_ai(db: Session, words: list[Word]) -> tuple[dict[int, dict], str | None]:
    """단어별 AI 빈칸 문장. (word_id → 문장, 오류 메시지). 실패해도 예외를 던지지 않는다(예문만으로 진행)."""
    from app.ai.cloze_schema import PROMPT_VERSION, ClozeGen, ClozeVerify
    from app.ai.errors import AIError
    from app.ai.prompts import CLOZE_GEN_PROMPT, CLOZE_SYSTEM, CLOZE_VERIFY_PROMPT
    from app.ai.service import generate

    words = words[:MAX_AI_WORDS]
    if not words:
        return {}, None
    req = [{"word_id": w.id, "word": w.lemma or w.surface, "reading": w.hiragana, "pos": w.pos,
            "meanings_ko": [m.meaning for m in w.meanings][:3], "level": w.jlpt_level} for w in words]
    payload = json.dumps(req, ensure_ascii=False)
    try:
        gen, _ = generate(db, task="cloze_gen", system=CLOZE_SYSTEM, prompt=CLOZE_GEN_PROMPT + payload, response_model=ClozeGen,
                          cache_payload=f"{PROMPT_VERSION}:{hashlib.sha256(payload.encode()).hexdigest()}")
    except AIError as e:
        log.warning("빈칸 문장 생성 실패: %s", type(e).__name__)
        return {}, e.message
    by_id = {w.id: w for w in words}
    checked: dict[int, dict] = {}
    for it in gen.items:
        w = by_id.get(it.word_id)
        if not w or it.word_id in checked:
            continue
        b = _rule_check(w, it.sentence, it.answer_in_sentence)
        if b:
            checked[it.word_id] = {**b, "translation": it.translation_ko, "hint": it.hint_ko, "source": "ai"}
    if not checked:
        return {}, "AI가 만든 문장이 검사를 통과하지 못했습니다."
    vreq = [{"word_id": wid, "sentence_with_blank": c["blank"], "answer": c["answer"],
             "meaning_ko": ", ".join(m.meaning for m in by_id[wid].meanings[:2])} for wid, c in checked.items()]
    vpayload = json.dumps(vreq, ensure_ascii=False)
    try:
        ver, _ = generate(db, task="cloze_verify", system=CLOZE_SYSTEM, prompt=CLOZE_VERIFY_PROMPT + vpayload,
                          response_model=ClozeVerify,
                          cache_payload=f"{PROMPT_VERSION}:{hashlib.sha256(vpayload.encode()).hexdigest()}")
    except AIError as e:
        # 검증을 못 했으면 AI 문장은 쓰지 않는다
        return {}, e.message
    ok = {v.word_id for v in ver.items if v.fits and v.unique}
    out = {wid: c for wid, c in checked.items() if wid in ok}
    dropped = len(checked) - len(out)
    return out, (f"AI 문장 {dropped}개는 검증에서 제외했습니다." if dropped else None)
