"""활용 학습: 단어별 활용표(규칙), 그룹 판정, AI 설명 보완(선택)."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Word
from app.nlp import conjugate as cj
from app.nlp import morph
from app.nlp.normalize import normalize_reading

CONJ_POS = ("verb", "i_adj", "na_adj")


def resolve(word: Word) -> tuple[str | None, str]:
    """(동사 그룹, 읽기). 단어에 그룹이 없으면 형태소 사전으로 판정(규칙)."""
    reading = normalize_reading(word.hiragana) if word.hiragana else ""
    group = word.verb_group
    if word.pos == "verb" and (not group or not reading):
        info = morph.analyze_word(word.lemma or word.surface) if morph.available() else None
        if info:
            group = group or info.verb_group
            reading = reading or normalize_reading(info.reading or "")
    if not reading and word.pos in ("i_adj", "na_adj") and morph.available():
        reading = normalize_reading(morph.reading_of(word.lemma or word.surface))
    return group, reading


def table(word: Word) -> dict:
    group, reading = resolve(word)
    base = {"word": {"id": word.id, "surface": word.surface, "hiragana": word.hiragana, "pos": word.pos,
                     "meanings": [m.meaning for m in word.meanings]},
            "group": None, "group_label": None, "group_rule": None, "forms": [], "error": None,
            "group_source": "user" if word.verb_group else "rule"}
    try:
        g, forms = cj.conjugate(word.lemma or word.surface, reading, word.pos, group)
    except cj.ConjugationError as e:
        base["error"] = str(e)
        return base
    base.update(group=g, group_label=cj.GROUP_LABEL.get(g), group_rule=cj.GROUP_RULES.get(g),
                forms=[f.to_dict() for f in forms])
    return base


def forms_of(word: Word) -> list[cj.Form]:
    group, reading = resolve(word)
    try:
        return cj.conjugate(word.lemma or word.surface, reading, word.pos, group)[1]
    except cj.ConjugationError:
        return []


def targets(db: Session, pos: str | None = None, q: str | None = None, limit: int = 300) -> list[dict]:
    stmt = select(Word).where(Word.pos.in_([pos] if pos in CONJ_POS else CONJ_POS))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Word.surface.like(like), Word.hiragana.like(like), Word.lemma.like(like)))
    rows = db.scalars(stmt.options(selectinload(Word.meanings)).order_by(Word.reading_norm, Word.id).limit(limit)).all()
    out = []
    for w in rows:
        g, _ = resolve(w)
        g = g if w.pos == "verb" else {"i_adj": "i", "na_adj": "na"}[w.pos]
        out.append({"id": w.id, "surface": w.lemma or w.surface, "hiragana": w.hiragana, "pos": w.pos,
                    "group": g, "group_label": cj.GROUP_LABEL.get(g or "", "그룹 미상"),
                    "meanings": [m.meaning for m in w.meanings], "status": w.status})
    return out


def ai_explain(db: Session, word: Word) -> dict:
    """규칙으로 만든 활용표를 AI가 검토·설명한다. 표는 바꾸지 않고 제안만 돌려준다."""
    from app.ai.conj_schema import PROMPT_VERSION, ConjExplain
    from app.ai.prompts import CONJ_PROMPT, CONJ_SYSTEM
    from app.ai.service import generate

    t = table(word)
    if t["error"]:
        raise cj.ConjugationError(t["error"])
    payload = json.dumps({"word": word.lemma or word.surface, "reading": word.hiragana, "pos": word.pos,
                          "group": t["group_label"], "meanings_ko": t["word"]["meanings"],
                          "forms": [{"form_type": f["form_type"], "label": f["label"], "form": f["form"]} for f in t["forms"]]},
                         ensure_ascii=False)
    result, cached = generate(db, task="conj_explain", system=CONJ_SYSTEM, prompt=CONJ_PROMPT + payload,
                              response_model=ConjExplain,
                              cache_payload=f"{PROMPT_VERSION}:{hashlib.sha256(payload.encode()).hexdigest()}")
    valid = {f["form_type"]: f["form"] for f in t["forms"]}
    # 규칙 결과와 같은 '수정 제안'이나 없는 활용형에 대한 제안은 버린다
    corrections = [c.model_dump() for c in result.corrections
                   if c.form_type in valid and c.suggested_form and c.suggested_form != valid[c.form_type]]
    return {"notes": result.notes_ko, "exceptions": result.exceptions_ko, "corrections": corrections, "cached": cached}
