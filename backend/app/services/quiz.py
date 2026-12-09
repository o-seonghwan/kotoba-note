"""퀴즈 출제·채점·정답 인정·오답 노트.

문제와 정답은 서버(quiz_sessions.questions)에 두고, 화면에는 답하기 전까지 정답을 보내지 않는다.
세션이 서버에 저장되므로 화면을 떠났다가 이어서 풀 수 있다.
"""
from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.models import DailyLearning, QuizResult, QuizSession, ReviewLog, Word, WordRelation
from app.nlp.normalize import has_kanji, normalize_reading
from app.schemas.study import QuizCreate
from app.services import answer_check, mastery, stats_log, study
from app.srs import scheduler as srs

MC_TYPES = {"mc_meaning", "mc_word", "mc_reading", "mc_kanji", "mc_listen", "conj_mc", "cloze_mc"}
CONJ_TYPES = {"conj_mc", "conj_input"}
CLOZE_TYPES = {"cloze_mc", "cloze_input"}
EXAM_GRACE_SEC = 5
LISTEN_TYPES = {"mc_listen", "listen_input"}
READING_TYPES = {"mc_reading", "in_reading", "mc_kanji", "in_kanji"}
# 문제 유형만으로 확실히 정해지는 오답 유형. 뜻 문제는 '기억 못 함'인지 '비슷한 단어 혼동'인지 알 수 없어 비워 둔다.
AUTO_ERROR_TYPE = {"mc_reading": "reading", "in_reading": "reading", "mc_kanji": "kanji", "in_kanji": "kanji",
                   "mc_listen": "listening", "listen_input": "listening",
                   "conj_mc": "conjugation", "conj_input": "conjugation"}
TYPE_LABEL = {
    "mc_meaning": "일본어 → 뜻 고르기", "mc_word": "뜻 → 일본어 고르기", "mc_reading": "한자 → 읽기 고르기",
    "mc_kanji": "히라가나 → 한자 고르기", "mc_listen": "듣고 단어 고르기", "in_meaning": "뜻 직접 입력",
    "in_word": "일본어 직접 입력", "in_reading": "히라가나 직접 입력", "in_kanji": "한자 직접 입력",
    "listen_input": "듣고 입력", "conj_mc": "활용형 고르기", "conj_input": "활용형 직접 입력",
    "cloze_mc": "예문 빈칸 고르기", "cloze_input": "예문 빈칸 입력",
}


class QuizError(ValueError):
    pass


class ExamExpired(QuizError):
    """제한 시간이 지나 자동으로 끝난 시험 (자동 종료는 저장해야 한다)."""


# ───────────────────────── 출제 ─────────────────────────

def _meanings(w: Word) -> list[str]:
    return [m.meaning for m in w.meanings]


def _meaning_label(w: Word) -> str:
    return ", ".join(_meanings(w)[:2])


def _kanji_ok(w: Word) -> bool:
    return has_kanji(w.surface) and bool(w.hiragana) and normalize_reading(w.hiragana) != normalize_reading(w.surface)


def supports(w: Word, qtype: str, ctx: dict | None = None) -> bool:
    ctx = ctx or {}
    if qtype in CONJ_TYPES:
        return bool(ctx.get("forms", {}).get(w.id))
    if qtype in CLOZE_TYPES:
        return w.id in ctx.get("cloze", {})
    if qtype in ("mc_meaning", "mc_word", "in_meaning", "in_word"):
        return bool(w.meanings)
    if qtype in READING_TYPES:
        return _kanji_ok(w)
    return True  # 듣기: 표기만 있어도 가능


def _meaning_keys(w: Word) -> set[str]:
    keys = set()
    for m in _meanings(w):
        keys |= answer_check.ko_variants(m)
    return keys


def _synonym_texts(db: Session, w: Word) -> set[str]:
    rows = db.scalars(select(WordRelation.target_text).where(
        WordRelation.word_id == w.id, WordRelation.relation_type == "synonym")).all()
    return {answer_check.norm_ja(t) for t in rows}


def _too_close_in_meaning(a_keys: set[str], b: Word) -> bool:
    """의미가 같거나 한쪽 뜻이 다른 쪽에 포함되면(유의어) 오답 선택지로 쓰지 않는다."""
    b_keys = _meaning_keys(b)
    if a_keys & b_keys:
        return True
    return any(len(x) >= 2 and len(y) >= 2 and (x in y or y in x) for x in a_keys for y in b_keys)


def _label(w: Word, qtype: str) -> str | None:
    if qtype == "mc_meaning":
        return _meaning_label(w) or None
    if qtype == "mc_reading":
        return normalize_reading(w.hiragana) if w.hiragana else None
    if qtype == "mc_kanji":
        return w.surface if has_kanji(w.surface) else None
    return w.surface  # mc_word, mc_listen


def pick_distractors(db: Session, target: Word, pool: list[Word], qtype: str, n: int = 3,
                     rng: random.Random | None = None) -> list[Word]:
    rng = rng or random
    t_label = _label(target, qtype)
    t_keys = _meaning_keys(target)
    t_reading = normalize_reading(target.hiragana or target.surface)
    syn = _synonym_texts(db, target)
    scored = []
    for w in pool:
        if w.id == target.id:
            continue
        label = _label(w, qtype)
        if not label or label == t_label:
            continue
        if answer_check.norm_ja(w.surface) == answer_check.norm_ja(target.surface) or answer_check.norm_ja(w.surface) in syn:
            continue
        if normalize_reading(w.hiragana or w.surface) == t_reading:
            continue  # 같은 읽기(동음이의어)는 듣기·읽기 문제에서 정답이 둘이 된다
        if qtype in ("mc_meaning", "mc_word", "mc_listen") and t_keys and _too_close_in_meaning(t_keys, w):
            continue
        score = 0.0
        score += 3 if w.pos and w.pos == target.pos else 0
        score += 2 if w.jlpt_level and w.jlpt_level == target.jlpt_level else 0
        score -= abs(len(label) - len(t_label or "")) * 0.3
        score += rng.random() * 1.5
        scored.append((score, w))
    scored.sort(key=lambda x: -x[0])
    chosen: list[Word] = []
    labels = {t_label}
    for _, w in scored[: max(n * 3, 8)]:
        lab = _label(w, qtype)
        if lab not in labels:
            chosen.append(w)
            labels.add(lab)
    rng.shuffle(chosen)
    return chosen[:n]


def _accepted_ja(w: Word) -> list[str]:
    vals = [w.surface, w.lemma, w.kanji, w.hiragana, w.katakana, *[r.reading for r in w.readings]]
    return [v for v in dict.fromkeys(vals) if v]


def _default_explanation(w: Word) -> str:
    reading = w.hiragana or w.katakana
    head = w.surface + (f"({reading})" if reading and reading != w.surface else "")
    return head + (f" — {', '.join(_meanings(w))}" if w.meanings else "")


def _conj_question(q: dict, w: Word, ctx: dict, rng) -> dict | None:
    from app.nlp import conjugate as cj
    forms = ctx["forms"][w.id]
    wanted = set(ctx.get("conj_forms") or [])
    cands = [f for f in forms[1:] if not wanted or f.form_type in wanted]
    if not cands:
        return None
    f = rng.choice(cands)
    base = forms[0]
    q["prompt"].update(text=base.form, reading=base.reading if base.reading != base.form else None,
                       ask=f"{f.label}은?", hint=ctx.get("group_label", {}).get(w.id))
    q["accepted_ja"] = [v for v in dict.fromkeys([f.form, f.reading, *f.accepted]) if v]
    q["display"] = f.form + (f" ({f.reading})" if f.reading != f.form else "")
    q["explanation"] = f"{f.label}: {f.rule}"
    q["form_type"] = f.form_type
    if q["type"] == "conj_mc":
        wrong = cj.wrong_variants(base.form, base.reading, w.pos, ctx.get("groups", {}).get(w.id), f.form_type)
        others = [x.form for x in forms if x.form != f.form]
        rng.shuffle(others)
        opts = [o for o in dict.fromkeys(wrong + others) if o not in q["accepted_ja"]][:3]
        if len(opts) < 3:
            return None
        options = [f.form] + opts
        order = list(range(4))
        rng.shuffle(order)
        q["choices"] = [options[i] for i in order]
        q["correct_choice"] = order.index(0)
    return q


def build_question(db: Session, w: Word, qtype: str, pool: list[Word], index: int,
                   rng: random.Random | None = None, ctx: dict | None = None) -> dict | None:
    rng = rng or random
    ctx = ctx or {}
    reading = w.hiragana or w.katakana
    q: dict = {"index": index, "word_id": w.id, "type": qtype, "prompt": {}, "choices": None,
               "correct_choice": None, "accepted_ja": [], "accepted_ko": [], "answered": False,
               "explanation": _default_explanation(w)}
    p = q["prompt"]
    if qtype in CONJ_TYPES:
        return _conj_question(q, w, ctx, rng)
    if qtype in CLOZE_TYPES:
        c = ctx["cloze"][w.id]
        p.update(text=c["blank"], style="sentence", hint=c.get("hint") or (_meaning_label(w) or None),
                 ask="빈칸에 알맞은 단어(기본형)는?" if qtype == "cloze_mc" else "빈칸에 들어갈 말을 문장 속 형태 그대로 입력하세요",
                 source=c["source"])
        q["explanation"] = c["sentence"] + (f" — {c['translation']}" if c.get("translation") else "") + \
            f" / 정답: {c['answer']}" + (" (AI가 만들고 검증한 문장)" if c["source"] == "ai" else "")
        if qtype == "cloze_mc":
            ds = pick_distractors(db, w, pool, "mc_word", 3, rng)
            if len(ds) < 3:
                return None
            options = [w.surface] + [d.surface for d in ds]
            order = list(range(4))
            rng.shuffle(order)
            q["choices"] = [options[i] for i in order]
            q["correct_choice"] = order.index(0)
            q["display"] = w.surface
        else:
            acc = [c["answer"], c.get("answer_reading")]
            if c["answer"] in (w.surface, w.lemma, w.kanji):
                acc += _accepted_ja(w)
            q["accepted_ja"] = [v for v in dict.fromkeys(acc) if v]
            q["display"] = c["answer"] + (f" ({c['answer_reading']})" if c.get("answer_reading") and c["answer_reading"] != c["answer"] else "")
        return q
    if qtype in ("mc_meaning", "in_meaning"):
        p.update(text=w.surface, reading=reading, ask="뜻은?")
        q["accepted_ko"] = _meanings(w)
        q["display"] = ", ".join(_meanings(w))
    elif qtype in ("mc_word", "in_word"):
        p.update(text=", ".join(_meanings(w)), ask="일본어로?", lang="ko")
        q["accepted_ja"] = _accepted_ja(w)
        q["display"] = f"{w.surface}" + (f" ({reading})" if reading and reading != w.surface else "")
    elif qtype in ("mc_reading", "in_reading"):
        p.update(text=w.surface, ask="읽는 법은?")
        q["accepted_ja"] = [v for v in dict.fromkeys([w.hiragana, w.katakana, *[r.reading for r in w.readings]]) if v]
        q["display"] = normalize_reading(w.hiragana)
    elif qtype in ("mc_kanji", "in_kanji"):
        p.update(text=normalize_reading(w.hiragana), ask="한자로?", hint=_meaning_label(w) or None)
        q["accepted_ja"] = [v for v in dict.fromkeys([w.surface, w.kanji, w.lemma]) if v and has_kanji(v)]
        q["display"] = w.surface
    elif qtype in LISTEN_TYPES:
        p.update(audio_text=reading or w.surface, ask="들리는 단어는?" if qtype == "mc_listen" else "일본어 또는 뜻을 입력하세요")
        q["accepted_ja"] = _accepted_ja(w)
        q["accepted_ko"] = _meanings(w) if qtype == "listen_input" else []
        q["display"] = w.surface + (f" ({reading})" if reading and reading != w.surface else "") + \
            (f" — {', '.join(_meanings(w))}" if w.meanings else "")
    else:
        return None

    if qtype in MC_TYPES:  # 뜻·표기·읽기·듣기 객관식
        ds = pick_distractors(db, w, pool, qtype, 3, rng)
        if len(ds) < 3:
            return None
        options = [_label(w, qtype)] + [_label(d, qtype) for d in ds]
        order = list(range(4))
        rng.shuffle(order)
        q["choices"] = [options[i] for i in order]
        q["correct_choice"] = order.index(0)
        q["distractor_ids"] = [d.id for d in ds]
    return q


def build_context(db: Session, words: list[Word], types: list[str], body: QuizCreate) -> dict:
    """활용형 표·빈칸 문장처럼 문제를 만들기 전에 한 번에 준비할 정보."""
    ctx: dict = {"forms": {}, "groups": {}, "group_label": {}, "cloze": {}, "conj_forms": body.conj_forms}
    if any(t in CONJ_TYPES for t in types):
        from app.nlp import conjugate as cj
        from app.services import conjugation
        for w in words:
            if w.pos in conjugation.CONJ_POS:
                forms = conjugation.forms_of(w)
                if forms:
                    g, _ = conjugation.resolve(w)
                    ctx["forms"][w.id] = forms
                    ctx["groups"][w.id] = g
                    ctx["group_label"][w.id] = cj.GROUP_LABEL.get(g if w.pos == "verb" else {"i_adj": "i", "na_adj": "na"}[w.pos])
    if any(t in CLOZE_TYPES for t in types):
        from app.services import cloze
        need_ai = []
        for w in words:
            c = cloze.from_examples(w)
            if c:
                ctx["cloze"][w.id] = c
            else:
                need_ai.append(w)
        if body.cloze_ai and need_ai:
            from app.ai.service import ai_available
            if ai_available():
                gen, note = cloze.generate_ai(db, need_ai)
                ctx["cloze"].update(gen)
                if note:
                    ctx["cloze_note"] = note
            else:
                ctx["cloze_note"] = "AI 기능이 꺼져 있어 저장된 예문으로만 출제했습니다."
    return ctx


def create_session(db: Session, body: QuizCreate, rng: random.Random | None = None) -> QuizSession:
    rng = rng or random.Random()
    words = study.select_words(db, body.scope)
    if not words:
        raise QuizError("조건에 맞는 단어가 없습니다. 학습 범위를 바꿔 보세요.")
    pool = db.scalars(select(Word).options(selectinload(Word.meanings))).all()
    types = list(dict.fromkeys(body.types))
    ctx = build_context(db, words, types, body)
    questions: list[dict] = []
    skipped = 0
    for w in words:
        options = [t for t in types if supports(w, t, ctx)]
        rng.shuffle(options)
        # 객관식 선택지가 모자라면 같은 단어로 고른 다른 유형을 시도한다
        q = None
        for t in options:
            q = build_question(db, w, t, pool, len(questions), rng, ctx)
            if q:
                break
        if q:
            questions.append(q)
        else:
            skipped += 1
    if not questions:
        if any(t in MC_TYPES for t in types) and len(pool) < 4:
            raise QuizError("객관식 문제는 단어가 4개 이상 있어야 만들 수 있습니다. 주관식 유형을 함께 골라 보세요.")
        if set(types) <= CLOZE_TYPES:
            raise QuizError(ctx.get("cloze_note") or "빈칸 문제를 만들 예문이 없습니다. 단어에 예문을 추가하거나 AI 예문 생성을 켜 보세요.")
        if set(types) <= CONJ_TYPES:
            raise QuizError("활용 문제를 만들 동사·형용사가 없습니다. (동사는 그룹과 읽기가 필요)")
        raise QuizError("고른 문제 유형으로 만들 수 있는 문제가 없습니다. (예: 한자 문제는 한자와 읽기가 모두 있는 단어만 가능)")
    config = {**body.model_dump(), "skipped": skipped}
    if ctx.get("cloze_note"):
        config["cloze_note"] = ctx["cloze_note"]
    session = QuizSession(mode=body.mode, config=config, questions=questions,
                          progress=0, total=len(questions), correct=0, started_at=datetime.now())
    db.add(session)
    db.flush()
    return session


# ───────────────────────── 화면용 변환 ─────────────────────────

def _result_view(q: dict, r: QuizResult | None, w: Word | None) -> dict | None:
    if not q.get("answered"):
        return None
    return {
        "result_id": q.get("result_id"), "is_correct": r.is_correct if r else q.get("is_correct"),
        "user_answer": q.get("user_answer"), "choice": q.get("choice"), "correct_choice": q.get("correct_choice"),
        "correct_answer": q.get("display"), "accepted": (q.get("accepted_ja") or []) + (q.get("accepted_ko") or []),
        "error_type": r.error_type if r else None, "manually_overridden": r.manually_overridden if r else False,
        "ai_explanation": r.ai_explanation if r else None, "explanation": q.get("explanation"),
        "word": {"id": w.id, "surface": w.surface, "hiragana": w.hiragana, "meanings": _meanings(w)} if w else None,
    }


def question_view(q: dict, r: QuizResult | None = None, w: Word | None = None, hide: bool = False) -> dict:
    """hide=True(시험 진행 중)이면 답했는지만 알려 주고 채점 결과·정답은 숨긴다."""
    kind = "mc" if q["type"] in MC_TYPES else "input"
    lang = None
    if kind == "input":
        lang = {"in_meaning": "ko", "listen_input": "any"}.get(q["type"], "ja")
    return {"index": q["index"], "type": q["type"], "type_label": TYPE_LABEL[q["type"]], "kind": kind,
            "input_lang": lang, "prompt": q["prompt"], "choices": q["choices"], "answered": q.get("answered", False),
            "result": None if hide else _result_view(q, r, w), "word_id": q["word_id"]}


def deadline(s: QuizSession) -> datetime | None:
    limit = (s.config or {}).get("time_limit_sec")
    if s.mode != "exam" or not limit or not s.started_at:
        return None
    from datetime import timedelta
    return s.started_at + timedelta(seconds=limit)


def _analysis(s: QuizSession, qs: list[dict], words: dict[int, Word]) -> dict:
    by_type: dict[str, dict] = {}
    by_pos: dict[str, dict] = {}
    for q, raw in zip(qs, s.questions):
        t = by_type.setdefault(q["type"], {"type": q["type"], "label": q["type_label"], "total": 0, "answered": 0, "correct": 0})
        w = words.get(raw["word_id"])
        pos = (w.pos if w else "") or ""
        b = by_pos.setdefault(pos, {"pos": pos, "total": 0, "answered": 0, "correct": 0})
        for d in (t, b):
            d["total"] += 1
            if q["result"]:
                d["answered"] += 1
                d["correct"] += 1 if q["result"]["is_correct"] else 0
    return {"by_type": list(by_type.values()), "by_pos": list(by_pos.values()),
            "unanswered": sum(1 for q in qs if not q["result"]), "duration_sec": s.duration_sec}


def session_view(db: Session, s: QuizSession) -> dict:
    rids = [q["result_id"] for q in s.questions if q.get("result_id")]
    results = {r.id: r for r in db.scalars(select(QuizResult).where(QuizResult.id.in_(rids)))} if rids else {}
    wids = {q["word_id"] for q in s.questions if q.get("answered")}
    if s.mode == "exam" and s.finished_at:
        wids = {q["word_id"] for q in s.questions}
    words = {w.id: w for w in db.scalars(select(Word).where(Word.id.in_(wids)).options(selectinload(Word.meanings)))} if wids else {}
    hide = s.mode == "exam" and not s.finished_at
    qs = [question_view(q, results.get(q.get("result_id")), words.get(q["word_id"]), hide) for q in s.questions]
    if s.finished_at:  # 끝난 뒤에는 안 푼 문제의 정답·해설도 보여 준다
        for v, q in zip(qs, s.questions):
            if not q.get("answered"):
                v["reveal"] = {"answer": q.get("display", ""), "explanation": q.get("explanation")}
    correct = sum(1 for q in qs if q["result"] and q["result"]["is_correct"])
    dl = deadline(s)
    return {"id": s.id, "mode": s.mode, "config": s.config, "total": len(qs), "answered": sum(1 for q in qs if q["answered"]),
            "correct": None if hide else correct, "started_at": s.started_at, "finished_at": s.finished_at,
            "deadline": dl, "server_now": datetime.now(), "questions": qs,
            "analysis": _analysis(s, qs, words) if s.finished_at else None}


def expire_if_needed(db: Session, s: QuizSession, now: datetime | None = None) -> bool:
    """제한 시간이 지난 시험은 자동으로 끝낸다."""
    now = now or datetime.now()
    dl = deadline(s)
    if dl and not s.finished_at and now > dl:
        s.finished_at = dl
        s.duration_sec = int((dl - s.started_at).total_seconds())
        db.flush()
        return True
    return False


def get_session(db: Session, session_id: int) -> QuizSession:
    from app.services.words import NotFoundError
    s = db.get(QuizSession, session_id)
    if not s:
        raise NotFoundError(f"퀴즈(ID {session_id})를 찾을 수 없습니다.")
    return s


# ───────────────────────── 채점 ─────────────────────────

def _srs_for_quiz(word: Word, correct: bool, now: datetime) -> tuple[bool, int]:
    """오답은 항상 '다시'로 반영(더 자주 복습). 정답은 복습 예정이거나 신규 단어일 때만 '보통'으로 반영 —
    예정 전에 퀴즈를 반복해 간격만 부풀리는 것을 막는다."""
    if not correct:
        return True, srs.AGAIN
    cs = mastery.card_state(word.review_card)
    return (cs.reps == 0 or srs.is_due(cs, now)), srs.GOOD


def answer(db: Session, session_id: int, index: int, user_answer: str | None, choice: int | None,
           elapsed_ms: int | None, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    s = get_session(db, session_id)
    dl = deadline(s)
    if dl and not s.finished_at and now > dl + timedelta(seconds=EXAM_GRACE_SEC):
        expire_if_needed(db, s, now)
        raise ExamExpired("시험 시간이 끝났습니다. 결과를 확인하세요.")
    if s.finished_at:
        raise QuizError("이미 끝난 퀴즈입니다.")
    if index >= len(s.questions):
        raise QuizError("문제 번호가 올바르지 않습니다.")
    questions = copy.deepcopy(s.questions)
    q = questions[index]
    word = db.scalar(select(Word).where(Word.id == q["word_id"]).options(
        selectinload(Word.meanings), selectinload(Word.review_card)))
    hide = s.mode == "exam"
    if q.get("answered"):  # 중복 제출(더블 클릭·재시도)은 기록을 늘리지 않는다
        return question_view(q, db.get(QuizResult, q.get("result_id")), word, hide)
    if word is None:
        raise QuizError("이 문제의 단어가 삭제되었습니다. 다음 문제로 넘어가세요.")

    if q["type"] in MC_TYPES:
        if choice is None:
            raise QuizError("보기를 선택해 주세요.")
        correct = choice == q["correct_choice"]
        shown = q["choices"][choice] if 0 <= choice < len(q["choices"]) else ""
    else:
        if not (user_answer or "").strip():
            raise QuizError("답을 입력해 주세요.")
        correct = answer_check.check(user_answer, q["accepted_ja"], q["accepted_ko"])
        shown = user_answer.strip()

    streak_before = word.streak or 0
    if q["type"] in CONJ_TYPES:
        # 활용 문제는 단어 뜻을 기억하는지와 다른 능력이라 단어 숙련도·복습 일정에 넣지 않는다 (기록·오답 노트에만)
        study.record_quiz_only(db, correct=correct, elapsed_ms=elapsed_ms, now=now)
        outcome = study.Outcome(card_before={}, srs_applied=False, review_log_id=None)
    else:
        apply, rating = _srs_for_quiz(word, correct, now)
        outcome = study.apply_result(db, word, correct=correct, rating=rating, mode=f"quiz:{q['type']}",
                                     elapsed_ms=elapsed_ms, apply_srs=apply, quiz=True,
                                     listening=q["type"] in LISTEN_TYPES, now=now)
    prompt_text = q["prompt"].get("text") or "(음성) " + (q["prompt"].get("audio_text") or "")
    r = QuizResult(session_id=s.id, word_id=word.id, question_type=q["type"], prompt=prompt_text[:500],
                   user_answer=shown[:200], correct_answer=q.get("display", "")[:500], is_correct=correct,
                   error_type=None if correct else AUTO_ERROR_TYPE.get(q["type"]), answered_at=now)
    db.add(r)
    db.flush()
    mastery.recompute(db, word, now)  # 방금 기록한 퀴즈 결과까지 반영해 숙련도를 다시 계산
    if q["type"] not in CONJ_TYPES:
        stats_log.snapshot_mastered(db, stats_log.today_row(db, now.date()))
    q.update(answered=True, is_correct=correct, user_answer=shown, choice=choice, result_id=r.id,
             card_before=outcome.card_before, review_log_id=outcome.review_log_id, srs_applied=outcome.srs_applied,
             streak_before=streak_before, answered_at=now.isoformat())
    s.questions = questions
    flag_modified(s, "questions")
    s.progress = sum(1 for x in questions if x.get("answered"))
    s.correct = sum(1 for x in questions if x.get("answered") and x.get("is_correct"))
    db.flush()
    return question_view(q, r, word, hide)


def finish(db: Session, session_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    s = get_session(db, session_id)
    if not s.finished_at:
        s.finished_at = now
        s.duration_sec = int((now - s.started_at).total_seconds()) if s.started_at else None
    db.flush()
    return session_view(db, s)


# ───────────────────────── 정답 인정 / 취소 ─────────────────────────

def _find_question(s: QuizSession, result_id: int) -> tuple[list[dict], dict]:
    questions = copy.deepcopy(s.questions)
    for q in questions:
        if q.get("result_id") == result_id:
            return questions, q
    raise QuizError("퀴즈 기록에서 문제를 찾지 못했습니다.")


def override(db: Session, result_id: int, is_correct: bool, now: datetime | None = None) -> QuizResult:
    """사용자가 채점 결과를 바꾼다. 단어 통계·일일 기록·숙련도를 함께 고친다.
    FSRS 일정은 이 답 이후에 다른 복습이 없을 때만 답하기 전 상태로 되돌려 다시 계산한다."""
    now = now or datetime.now()
    r = db.get(QuizResult, result_id)
    if not r:
        from app.services.words import NotFoundError
        raise NotFoundError("퀴즈 기록을 찾을 수 없습니다.")
    if r.is_correct == is_correct:
        return r
    if r.question_type in CONJ_TYPES:  # 활용 문제는 단어 통계를 바꾸지 않았으므로 결과·일일 기록만 고친다
        day = stats_log.today_row(db, r.answered_at.date())
        day.quiz_correct = max(day.quiz_correct + (1 if is_correct else -1), 0)
        r.is_correct, r.manually_overridden = is_correct, True
        r.error_type = None if is_correct else (r.error_type or "conjugation")
        s = db.get(QuizSession, r.session_id) if r.session_id else None
        if s:
            questions, q = _find_question(s, r.id)
            q["is_correct"] = is_correct
            s.questions = questions
            flag_modified(s, "questions")
            s.correct = sum(1 for x in questions if x.get("answered") and x.get("is_correct"))
        db.flush()
        return r
    word = db.scalar(select(Word).where(Word.id == r.word_id).options(selectinload(Word.review_card)))
    if word is None:
        raise QuizError("단어가 삭제되어 결과를 바꿀 수 없습니다.")

    s = db.get(QuizSession, r.session_id) if r.session_id else None
    questions, q = _find_question(s, r.id) if s else (None, None)

    # 단어 통계
    if is_correct:
        word.correct_count += 1
        word.wrong_count = max(word.wrong_count - 1, 0)
    else:
        word.wrong_count += 1
        word.correct_count = max(word.correct_count - 1, 0)
    latest_result = db.scalar(select(QuizResult.id).where(QuizResult.word_id == word.id)
                              .order_by(QuizResult.answered_at.desc(), QuizResult.id.desc()).limit(1))
    if latest_result == r.id and q is not None:
        word.streak = (q.get("streak_before", 0) + 1) if is_correct else 0

    # 일일 기록 (답한 날짜 기준)
    day = stats_log.today_row(db, r.answered_at.date())
    day.quiz_correct = max(day.quiz_correct + (1 if is_correct else -1), 0)

    # FSRS — 이 답 이후에 다른 복습 기록이 없을 때만 되돌려 다시 계산한다
    if q is not None and word.review_card is not None and q.get("card_before"):
        answered_at = datetime.fromisoformat(q["answered_at"]) if q.get("answered_at") else r.answered_at
        log_id = q.get("review_log_id")
        later = db.scalar(select(func.count()).select_from(ReviewLog).where(
            ReviewLog.word_id == word.id, ReviewLog.reviewed_at >= answered_at, ReviewLog.id != (log_id or -1))) or 0
        if later == 0:
            study.restore_card(word.review_card, q["card_before"])
            if log_id and (old := db.get(ReviewLog, log_id)):
                db.delete(old)
            db.flush()
            apply, rating = _srs_for_quiz(word, is_correct, answered_at)
            new_log_id = None
            if apply:
                before = mastery.card_state(word.review_card)
                cs = srs.review(before, rating, answered_at)
                study.set_card(word.review_card, cs)
                log = ReviewLog(word_id=word.id, rating=rating, mode=f"quiz:{r.question_type}"[:30],
                                reviewed_at=answered_at, due_before=before.due, due_after=cs.due)
                db.add(log)
                db.flush()
                new_log_id = log.id
            q.update(review_log_id=new_log_id, srs_applied=apply)

    r.is_correct = is_correct
    r.manually_overridden = True
    if is_correct:
        r.error_type = None
    elif r.error_type is None:
        r.error_type = AUTO_ERROR_TYPE.get(r.question_type)
    if q is not None:
        q["is_correct"] = is_correct
        s.questions = questions
        flag_modified(s, "questions")
        s.correct = sum(1 for x in questions if x.get("answered") and x.get("is_correct"))
    mastery.recompute(db, word, now)
    db.flush()
    if (today := db.scalar(select(DailyLearning).where(DailyLearning.date == now.date()))) is not None:
        stats_log.snapshot_mastered(db, today)
    return r


# ───────────────────────── 오답 노트 ─────────────────────────

def mistakes(db: Session, error_type: str | None = None, weak_only: bool = False) -> list[dict]:
    wrong = (select(QuizResult.word_id, func.count().label("n"), func.max(QuizResult.answered_at).label("last"))
             .where(QuizResult.is_correct.is_(False), QuizResult.word_id.is_not(None))
             .group_by(QuizResult.word_id).subquery())
    rows = db.execute(select(wrong.c.word_id, wrong.c.n, wrong.c.last).order_by(wrong.c.last.desc())).all()
    if not rows:
        return []
    ids = [r.word_id for r in rows]
    words = {w.id: w for w in db.scalars(select(Word).where(Word.id.in_(ids)).options(
        selectinload(Word.meanings), selectinload(Word.review_card)))}
    weak = {x["word_id"]: x for x in study.weak_words(db, limit=1000)}
    out = []
    for wid, n, last in rows:
        w = words.get(wid)
        if not w:
            continue
        latest = db.scalar(select(QuizResult).where(QuizResult.word_id == wid, QuizResult.is_correct.is_(False))
                           .order_by(QuizResult.answered_at.desc(), QuizResult.id.desc()).limit(1))
        if error_type == "none" and latest.error_type is not None:
            continue
        if error_type and error_type != "none" and latest.error_type != error_type:
            continue
        if weak_only and wid not in weak:
            continue
        recent = db.scalars(select(QuizResult.is_correct).where(QuizResult.word_id == wid)
                            .order_by(QuizResult.answered_at.desc(), QuizResult.id.desc()).limit(5)).all()
        out.append({
            "word": {"id": w.id, "surface": w.surface, "hiragana": w.hiragana, "meanings": _meanings(w),
                     "status": w.status, "pos": w.pos or "", "jlpt_level": w.jlpt_level},
            "wrong_count": n, "last_wrong_at": last, "recent_results": list(reversed([bool(x) for x in recent])),
            "weak": wid in weak, "recent_accuracy": weak[wid]["recent_accuracy"] if wid in weak else None,
            "latest": {"result_id": latest.id, "question_type": latest.question_type,
                       "type_label": TYPE_LABEL.get(latest.question_type, latest.question_type),
                       "prompt": latest.prompt, "user_answer": latest.user_answer,
                       "correct_answer": latest.correct_answer, "error_type": latest.error_type,
                       "ai_explanation": latest.ai_explanation, "answered_at": latest.answered_at},
        })
    return out


def set_error_type(db: Session, result_id: int, error_type: str | None) -> QuizResult:
    r = db.get(QuizResult, result_id)
    if not r:
        from app.services.words import NotFoundError
        raise NotFoundError("퀴즈 기록을 찾을 수 없습니다.")
    if r.is_correct:
        raise QuizError("정답 처리된 문제에는 오답 유형을 정할 수 없습니다.")
    r.error_type = error_type
    db.flush()
    return r


def recent_sessions(db: Session, unfinished_only: bool = False, limit: int = 5, mode: str = "practice") -> list[dict]:
    stmt = select(QuizSession).where(QuizSession.mode == mode)
    if unfinished_only:
        stmt = stmt.where(QuizSession.finished_at.is_(None), QuizSession.progress < QuizSession.total)
    rows = db.scalars(stmt.order_by(QuizSession.id.desc()).limit(limit)).all()
    for s in rows:
        expire_if_needed(db, s)
    if unfinished_only:
        rows = [s for s in rows if not s.finished_at]
    return [{"id": s.id, "mode": s.mode, "total": s.total, "answered": s.progress,
             "correct": s.correct if (s.mode != "exam" or s.finished_at) else None, "started_at": s.started_at,
             "finished_at": s.finished_at, "types": (s.config or {}).get("types", []),
             "time_limit_sec": (s.config or {}).get("time_limit_sec"), "duration_sec": s.duration_sec} for s in rows]


# ───────────────────────── AI 검토 (선택) ─────────────────────────

def ai_review(db: Session, result_id: int) -> dict:
    """주관식 답을 AI가 검토한다. 결과를 저장만 하고 채점은 바꾸지 않는다 — 인정 여부는 사용자가 정한다."""
    import hashlib
    import json

    from app.ai.prompts import QUIZ_REVIEW_PROMPT, QUIZ_REVIEW_SYSTEM
    from app.ai.quiz_schema import PROMPT_VERSION, QuizReview
    from app.ai.service import generate

    r = db.get(QuizResult, result_id)
    if not r:
        from app.services.words import NotFoundError
        raise NotFoundError("퀴즈 기록을 찾을 수 없습니다.")
    if r.question_type in MC_TYPES:
        raise QuizError("AI 검토는 직접 입력한 답에만 쓸 수 있습니다.")
    if r.question_type in CONJ_TYPES:
        raise QuizError("활용 문제는 규칙으로 채점하므로 AI 검토를 쓰지 않습니다. 해설의 규칙을 확인해 주세요.")
    w = db.scalar(select(Word).where(Word.id == r.word_id).options(selectinload(Word.meanings)))
    if w is None:
        raise QuizError("단어가 삭제되어 검토할 수 없습니다.")
    payload = json.dumps({
        "question_type": TYPE_LABEL.get(r.question_type, r.question_type), "word": w.surface, "reading": w.hiragana,
        "registered_meanings_ko": _meanings(w), "accepted_answer": r.correct_answer, "learner_answer": r.user_answer,
    }, ensure_ascii=False)
    result, cached = generate(db, task="quiz_review", system=QUIZ_REVIEW_SYSTEM, prompt=QUIZ_REVIEW_PROMPT + payload,
                              response_model=QuizReview,
                              cache_payload=f"{PROMPT_VERSION}:{hashlib.sha256(payload.encode()).hexdigest()}")
    label = {"correct": "정답으로 볼 수 있음", "incorrect": "틀린 답", "uncertain": "판단 어려움"}[result.verdict]
    r.ai_explanation = f"[AI 검토: {label}] {result.explanation_ko}"
    db.flush()
    return {"result_id": r.id, "verdict": result.verdict, "explanation": result.explanation_ko,
            "ai_explanation": r.ai_explanation, "cached": cached}
