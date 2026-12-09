"""학습 큐 구성·학습 결과 반영(플래시카드·퀴즈 공통)·취약 단어 선정."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import DailyLearning, QuizResult, ReviewCard, ReviewLog, SongWord, Word, WordbookWord
from app.nlp.normalize import has_kanji, normalize_reading
from app.schemas.study import StudyScope
from app.services import mastery, settings_store, stats_log
from app.srs import scheduler as srs

DIRECTIONS = ("jp_ko", "ko_jp", "kanji_kana", "kana_kanji", "audio_meaning", "example_word")
BLANK = "＿＿"
MAX_STUDY_SECONDS_PER_ITEM = 60  # 자리를 비운 시간까지 학습 시간으로 세지 않도록 문항당 상한


# ───────────────────────── 결과 반영 ─────────────────────────

def _card_dict(rc: ReviewCard) -> dict:
    return {k: (getattr(rc, k).isoformat() if isinstance(getattr(rc, k), datetime) else getattr(rc, k))
            for k in ("state", "step", "stability", "difficulty", "due", "last_review", "reps", "lapses",
                      "interval_days", "last_rating")}


def set_card(rc: ReviewCard, c: srs.CardState) -> None:
    rc.state, rc.step, rc.stability, rc.difficulty = c.state, c.step, c.stability, c.difficulty
    rc.due, rc.last_review, rc.reps, rc.lapses = c.due, c.last_review, c.reps, c.lapses
    rc.interval_days, rc.last_rating = c.interval_days, c.last_rating


def restore_card(rc: ReviewCard, snap: dict) -> None:
    for k, v in snap.items():
        if k in ("due", "last_review") and v:
            v = datetime.fromisoformat(v)
        setattr(rc, k, v)


def ensure_card(db: Session, word: Word) -> ReviewCard:
    if word.review_card is None:
        word.review_card = ReviewCard(word_id=word.id, state=srs.NEW, reps=0, lapses=0, interval_days=0)
        db.flush()
    return word.review_card


@dataclass
class Outcome:
    card_before: dict
    srs_applied: bool
    review_log_id: int | None


def apply_result(db: Session, word: Word, *, correct: bool, rating: int | None, mode: str,
                 elapsed_ms: int | None = None, apply_srs: bool = True, quiz: bool = False,
                 listening: bool = False, now: datetime | None = None) -> Outcome:
    """학습 1회의 결과를 단어 통계·FSRS·일일 기록·숙련도에 반영한다."""
    now = now or datetime.now()
    rc = ensure_card(db, word)
    before = srs_state = mastery.card_state(rc)
    snap = _card_dict(rc)
    was_new = (word.study_count or 0) == 0
    was_due = srs.is_due(before, now)
    log_id = None
    if apply_srs and rating:
        srs_state = srs.review(before, rating, now)
        set_card(rc, srs_state)
        log = ReviewLog(word_id=word.id, rating=rating, mode=mode[:30], reviewed_at=now, elapsed_ms=elapsed_ms,
                        due_before=before.due, due_after=srs_state.due)
        db.add(log)
        db.flush()
        log_id = log.id

    word.study_count = (word.study_count or 0) + 1
    if correct:
        word.correct_count = (word.correct_count or 0) + 1
        word.streak = (word.streak or 0) + 1
    else:
        word.wrong_count = (word.wrong_count or 0) + 1
        word.streak = 0
    word.last_studied_at = now

    day = stats_log.today_row(db, now.date())
    day.new_words += 1 if was_new else 0
    day.reviewed_words += 1 if (was_due and apply_srs) else 0
    if quiz:
        day.quiz_questions += 1
        day.quiz_correct += 1 if correct else 0
    if listening:
        day.listening_questions += 1
    if elapsed_ms and elapsed_ms > 0:
        day.study_seconds += min(int(elapsed_ms / 1000), MAX_STUDY_SECONDS_PER_ITEM)

    mastery.recompute(db, word, now)
    stats_log.snapshot_mastered(db, day)
    return Outcome(card_before=snap, srs_applied=bool(apply_srs and rating), review_log_id=log_id)


def record_quiz_only(db: Session, *, correct: bool, elapsed_ms: int | None, now: datetime | None = None) -> None:
    """단어 숙련도에 넣지 않는 문제(활용 등)의 일일 기록만 남긴다."""
    now = now or datetime.now()
    day = stats_log.today_row(db, now.date())
    day.quiz_questions += 1
    day.quiz_correct += 1 if correct else 0
    if elapsed_ms and elapsed_ms > 0:
        day.study_seconds += min(int(elapsed_ms / 1000), MAX_STUDY_SECONDS_PER_ITEM)


def review_flashcard(db: Session, word_id: int, rating: int, direction: str, elapsed_ms: int | None,
                     now: datetime | None = None) -> Word:
    word = get_word(db, word_id)
    apply_result(db, word, correct=rating >= srs.HARD, rating=rating, mode=f"flash:{direction}"[:30],
                 elapsed_ms=elapsed_ms, now=now)
    return word


# ───────────────────────── 큐 구성 ─────────────────────────

def _opts():
    return (selectinload(Word.meanings), selectinload(Word.readings), selectinload(Word.examples),
            selectinload(Word.review_card))


def get_word(db: Session, word_id: int) -> Word:
    from app.services.words import NotFoundError
    w = db.scalar(select(Word).where(Word.id == word_id).options(*_opts()))
    if not w:
        raise NotFoundError(f"단어(ID {word_id})를 찾을 수 없습니다.")
    return w


def _scoped(scope: StudyScope):
    stmt = select(Word).outerjoin(ReviewCard, ReviewCard.word_id == Word.id)
    if scope.word_ids:
        stmt = stmt.where(Word.id.in_(scope.word_ids))
    if scope.wordbook_id:
        stmt = stmt.where(Word.id.in_(select(WordbookWord.word_id).where(WordbookWord.wordbook_id == scope.wordbook_id)))
    if scope.song_id:
        sw = select(SongWord.word_id).where(SongWord.song_id == scope.song_id)
        if scope.song_filter == "frequent":
            sw = sw.where(SongWord.occurrences >= 2)
        stmt = stmt.where(Word.id.in_(sw))
        if scope.song_filter == "unknown":
            stmt = stmt.where(Word.status.in_(("unlearned", "review_needed")))
        elif scope.song_filter == "wrong":
            stmt = stmt.where(Word.wrong_count > 0)
    if scope.jlpt:
        levels = [j for j in scope.jlpt if j != "none"]
        c = [Word.jlpt_level.in_(levels)] if levels else []
        if "none" in scope.jlpt:
            c.append(Word.jlpt_level.is_(None))
        stmt = stmt.where(or_(*c))
    if scope.pos:
        stmt = stmt.where(Word.pos.in_(scope.pos))
    return stmt


def _due_cond(now: datetime):
    return and_(ReviewCard.reps > 0, ReviewCard.due.is_not(None), ReviewCard.due <= now)


def _new_cond():
    return or_(ReviewCard.id.is_(None), ReviewCard.reps == 0)


def select_words(db: Session, scope: StudyScope, now: datetime | None = None) -> list[Word]:
    now = now or datetime.now()
    base = _scoped(scope).options(*_opts())
    lim = scope.limit
    if scope.mode == "due":
        rows = db.scalars(base.where(_due_cond(now)).order_by(ReviewCard.due.asc()).limit(lim)).all()
    elif scope.mode == "new":
        rows = db.scalars(base.where(_new_cond()).order_by(Word.created_at.asc(), Word.id.asc()).limit(lim)).all()
    elif scope.mode == "wrong":
        rows = db.scalars(base.where(Word.wrong_count > 0).order_by(Word.wrong_count.desc(), Word.id).limit(lim)).all()
    elif scope.mode == "favorite":
        rows = db.scalars(base.where(Word.favorite.is_(True)).order_by(func.random()).limit(lim)).all()
    elif scope.mode == "weak":
        ids = [w["word_id"] for w in weak_words(db, limit=lim, scope=scope)]
        found = {w.id: w for w in db.scalars(base.where(Word.id.in_(ids))).all()}
        rows = [found[i] for i in ids if i in found]
    elif scope.mode == "all":
        rows = db.scalars(base.order_by(ReviewCard.due.asc().nulls_last(), Word.id).limit(lim)).all()
    else:  # mixed: 복습 예정 우선, 남는 자리는 신규 단어
        due = list(db.scalars(base.where(_due_cond(now)).order_by(ReviewCard.due.asc()).limit(lim)).all())
        rest = lim - len(due)
        new = list(db.scalars(base.where(_new_cond()).order_by(Word.created_at.asc(), Word.id.asc()).limit(rest)).all()) if rest > 0 else []
        rows = due + new
    rows = list(dict.fromkeys(rows))
    if scope.shuffle:
        random.shuffle(rows)
    return rows


def example_blank(word: Word) -> tuple[str, str | None, str] | None:
    """예문에서 단어 자리를 빈칸으로. (빈칸 문장, 해석, 원문) — 단어를 찾을 수 없는 예문은 쓰지 않는다."""
    cands = [word.surface, word.kanji, word.lemma, word.hiragana, word.katakana]
    if word.pos in ("verb", "i_adj") and len(word.lemma) >= 2:
        cands.append(word.lemma[:-1])  # 活用 어간: 食べる → 食べ(ました)
    cands = [c for c in dict.fromkeys(c for c in cands if c) if len(c) >= 1]
    for ex in word.examples:
        for c in sorted(cands, key=len, reverse=True):
            if c in ex.sentence:
                return ex.sentence.replace(c, BLANK, 1), ex.translation, ex.sentence
    return None


def available_directions(word: Word) -> list[str]:
    out = []
    has_meaning = bool(word.meanings)
    if has_meaning:
        out += ["jp_ko", "ko_jp", "audio_meaning"]
    if has_kanji(word.surface) and word.hiragana and normalize_reading(word.hiragana) != normalize_reading(word.surface):
        out += ["kanji_kana", "kana_kanji"]
    if example_blank(word):
        out.append("example_word")
    if not out:
        out = ["jp_ko"]  # 뜻이 없어도 표기·읽기 확인용으로는 볼 수 있다
    return out


def card_payload(word: Word, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    cs = mastery.card_state(word.review_card)
    ex = example_blank(word)
    return {
        "id": word.id, "surface": word.surface, "lemma": word.lemma, "kanji": word.kanji, "hiragana": word.hiragana,
        "katakana": word.katakana, "readings": [r.reading for r in word.readings], "pos": word.pos or "",
        "jlpt_level": word.jlpt_level, "meanings": [m.meaning for m in word.meanings], "status": word.status,
        "is_new": cs.reps == 0, "due": cs.due if cs.reps > 0 else None,
        "example": {"blank": ex[0], "translation": ex[1], "sentence": ex[2]} if ex else None,
        "directions": available_directions(word),
        "intervals": {str(k): v for k, v in srs.preview(cs, now).items()},
    }


# ───────────────────────── 취약 단어 ─────────────────────────

def weak_words(db: Session, limit: int = 50, scope: StudyScope | None = None) -> list[dict]:
    """최근 정답률과 누적 오답으로 선정. 기준: 오답 2회 이상이면서 최근 정답률 70% 미만,
    또는 오답 4회 이상이면서 최근 정답률 85% 미만."""
    stmt = _scoped(scope) if scope else select(Word)
    cands = db.scalars(stmt.where(Word.wrong_count >= 2).order_by(Word.wrong_count.desc()).limit(300)
                       .options(selectinload(Word.review_card), selectinload(Word.meanings))).all()
    out = []
    for w in cands:
        acc = mastery.recent_accuracy(mastery.gather(db, w).events)
        if acc is None:
            continue
        if (w.wrong_count >= 2 and acc < 0.7) or (w.wrong_count >= 4 and acc < 0.85):
            score = (1 - acc) * 2 + min(w.wrong_count, 10) / 10
            out.append({"word_id": w.id, "recent_accuracy": round(acc, 3), "wrong_count": w.wrong_count,
                        "score": round(score, 3)})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


# ───────────────────────── 요약 ─────────────────────────

def summary(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    end_today = datetime.combine(now.date(), datetime.max.time())
    due_now = db.scalar(select(func.count()).select_from(ReviewCard).where(_due_cond(now))) or 0
    due_today = db.scalar(select(func.count()).select_from(ReviewCard).where(
        ReviewCard.reps > 0, ReviewCard.due <= end_today)) or 0
    new_available = db.scalar(select(func.count()).select_from(Word).outerjoin(ReviewCard, ReviewCard.word_id == Word.id)
                              .where(_new_cond())) or 0
    total_words = db.scalar(select(func.count()).select_from(Word)) or 0
    upcoming = []
    for i in range(1, 8):
        start = datetime.combine((now + timedelta(days=i)).date(), datetime.min.time())
        n = db.scalar(select(func.count()).select_from(ReviewCard).where(
            ReviewCard.reps > 0, ReviewCard.due >= start, ReviewCard.due < start + timedelta(days=1))) or 0
        upcoming.append({"date": start.date().isoformat(), "count": n})
    mistakes = db.scalar(select(func.count(func.distinct(QuizResult.word_id))).where(QuizResult.is_correct.is_(False))) or 0
    # 조회만 한다 — 학습 기록이 없는 날의 행을 만들지 않는다
    day = db.scalar(select(DailyLearning).where(DailyLearning.date == now.date()))
    cfg = settings_store.get_all(db)
    return {
        "due_now": due_now, "due_today": due_today, "new_available": new_available, "total_words": total_words,
        "weak_count": len(weak_words(db, limit=500)), "mistake_words": mistakes, "upcoming": upcoming,
        "today": {
            "new_words": day.new_words if day else 0, "reviewed_words": day.reviewed_words if day else 0,
            "quiz_questions": day.quiz_questions if day else 0, "quiz_correct": day.quiz_correct if day else 0,
            "listening_questions": day.listening_questions if day else 0,
            "study_seconds": day.study_seconds if day else 0,
        },
        "goals": {k: cfg[k] for k in ("goal_new_words", "goal_review_words", "goal_listening", "goal_minutes")},
    }
