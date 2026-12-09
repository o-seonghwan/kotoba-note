"""홈 대시보드 — 오늘의 목표·달성률·학습 계획(복습 우선)·추천 단어·최근 단어·최근 노래·취약 단어."""
from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Song, SongWord, Word
from app.schemas.study import StudyScope
from app.services import songs as song_service
from app.services import stats, study

GOAL_KEYS = (("new", "goal_new_words", "new_words", "신규 단어"),
             ("review", "goal_review_words", "reviewed_words", "복습 단어"),
             ("listening", "goal_listening", "listening_questions", "듣기 퀴즈"),
             ("minutes", "goal_minutes", "study_minutes", "학습 시간(분)"))
BACKLOG_FACTOR = 2  # 복습 대기가 복습 목표의 2배를 넘으면 신규 학습을 제안하지 않는다


def _word_brief(w: Word) -> dict:
    return {"id": w.id, "surface": w.surface, "hiragana": w.hiragana, "status": w.status,
            "meaning": ", ".join(m.meaning for m in w.meanings[:2]) or None, "jlpt_level": w.jlpt_level}


def plan(summary: dict, goals: dict) -> dict:
    """오늘 남은 학습 계획. 복습 예정 단어를 먼저, 남은 신규 목표만큼 새 단어를 넣는다."""
    t = summary["today"]
    review_left = max(goals["goal_review_words"] - t["reviewed_words"], 0)
    new_left = max(goals["goal_new_words"] - t["new_words"], 0)
    review = min(summary["due_now"], review_left) if review_left else 0
    backlog = summary["due_now"] > max(goals["goal_review_words"], 1) * BACKLOG_FACTOR
    new = 0 if backlog else min(new_left, summary["new_available"])
    note = None
    if backlog:
        note = f"복습할 단어가 {summary['due_now']}개 밀려 있어 오늘은 복습을 먼저 하고 신규 학습은 쉬어 가요."
    elif summary["due_now"] > review:
        note = f"복습 목표 이후에도 복습할 단어가 {summary['due_now'] - review}개 남아 있어요."
    return {"review": review, "new": new, "total": review + new, "backlog": backlog, "note": note}


def home(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    s = study.summary(db, now)
    goals = s["goals"]
    today = dict(s["today"], study_minutes=round(s["today"]["study_seconds"] / 60, 1))

    goal_items, rates = [], []
    for key, goal_key, done_key, label in GOAL_KEYS:
        target, done = goals[goal_key], today[done_key]
        rate = min(done / target, 1.0) if target else None
        if rate is not None:
            rates.append(rate)
        goal_items.append({"key": key, "label": label, "target": target, "done": done,
                           "rate": round(rate, 3) if rate is not None else None})

    start_today = datetime.combine(now.date(), time.min)
    counts = dict(db.execute(select(Word.status, func.count()).group_by(Word.status)).all())
    studied_today = db.scalar(select(func.count()).select_from(Word).where(Word.last_studied_at >= start_today)) or 0
    added_today = db.scalar(select(func.count()).select_from(Word).where(Word.created_at >= start_today)) or 0

    p = plan(s, goals)
    recommended = []
    if p["total"]:
        # 미리보기는 순서가 일정해야 하므로 섞지 않는다. 복습 예정(가장 오래 밀린 것부터) → 신규
        rec = study.select_words(db, StudyScope(mode="mixed", limit=min(p["total"], 6), shuffle=False), now)
        recommended = [dict(_word_brief(w), reason="복습 예정" if (w.review_card and w.review_card.reps > 0) else "신규")
                       for w in rec]

    recent = db.scalars(select(Word).order_by(Word.created_at.desc(), Word.id.desc()).limit(5)
                        .options(selectinload(Word.meanings))).all()

    # 최근 학습한 노래 = 노래에 연결된 단어를 가장 최근에 학습한 노래
    last = (select(SongWord.song_id, func.max(Word.last_studied_at).label("last"))
            .join(Word, Word.id == SongWord.word_id).where(Word.last_studied_at.is_not(None))
            .group_by(SongWord.song_id).order_by(func.max(Word.last_studied_at).desc()).limit(3))
    song_rows = db.execute(last).all()
    song_map = {x.id: x for x in db.scalars(select(Song).where(Song.id.in_([r[0] for r in song_rows]))).all()}
    prog = song_service.song_progress(db, list(song_map))
    recent_songs = [{"id": sid, "title": song_map[sid].title, "artist": song_map[sid].artist,
                     "last_studied_at": last_at, **prog[sid]} for sid, last_at in song_rows if sid in song_map]

    weak = study.weak_words(db, limit=5)
    wmap = {w.id: w for w in db.scalars(select(Word).where(Word.id.in_([x["word_id"] for x in weak]))
                                         .options(selectinload(Word.meanings))).all()}
    weak_items = [dict(_word_brief(wmap[x["word_id"]]), recent_accuracy=x["recent_accuracy"], wrong_count=x["wrong_count"])
                  for x in weak if x["word_id"] in wmap]

    return {
        "total_words": s["total_words"],
        "unlearned_words": counts.get("unlearned", 0),
        "added_today": added_today,
        "mastered_words": counts.get("mastered", 0),
        "due_now": s["due_now"], "due_today": s["due_today"], "new_available": s["new_available"],
        "studied_today": studied_today,
        "today": today,
        "goals": goal_items,
        "goal_rate": round(sum(rates) / len(rates), 3) if rates else None,
        "streak": stats.streaks(stats.studied_days(db), now.date()),
        "plan": p,
        "recommended": recommended,
        "recent_words": [_word_brief(w) for w in recent],
        "recent_songs": recent_songs,
        "weak_words": weak_items, "weak_count": s["weak_count"],
    }
