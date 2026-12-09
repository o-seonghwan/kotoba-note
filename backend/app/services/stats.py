"""학습 통계 집계 — 실제 학습 기록(daily_learning·quiz_results·review_logs·words)만 사용한다.

- DB에 학습하지 않은 날의 기록을 만들지 않는다. 그래프용으로 빈 구간을 0으로 채우는 것은 응답에서만 한다.
- JLPT·숙련도 분포는 '저장된 단어장 기준' 현재 상태다(JLPT 전체 어휘 학습률·합격 가능성이 아님).
- 누적 암기 완료 수는 6단계부터 기록한 날짜별 스냅샷(daily_learning.mastered_total)만 보여 준다.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import DailyLearning, QuizResult, ReviewLog, Song, Word
from app.services import songs as song_service

Group = Literal["day", "week", "month"]
CONJ_PREFIX = "conj_"
MAX_DAY_BUCKETS = 120  # 일별 막대가 너무 많아지면 주별로 바꾼다
MAX_WEEK_BUCKETS = 106


def is_active(row: DailyLearning) -> bool:
    """학습한 날인지. 단어 등록만 한 날은 학습일로 세지 않는다."""
    return (row.new_words or 0) + (row.reviewed_words or 0) + (row.quiz_questions or 0) \
        + (row.listening_questions or 0) + (row.study_seconds or 0) > 0


def studied_days(db: Session) -> list[date]:
    return sorted(r.date for r in db.scalars(select(DailyLearning)).all() if is_active(r))


def streaks(days: list[date], today: date) -> dict:
    """현재 연속 학습일(오늘 또는 어제까지 이어진 경우)과 최장 연속 기록."""
    s = set(days)
    longest = run = 0
    prev: date | None = None
    for d in days:
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    cur = 0
    start = today if today in s else today - timedelta(days=1)
    while start in s:
        cur += 1
        start -= timedelta(days=1)
    return {"current": cur, "longest": longest, "studied_today": today in s,
            "last_studied": days[-1].isoformat() if days else None}


def _bucket(d: date, group: Group) -> date:
    if group == "week":
        return d - timedelta(days=d.weekday())  # 월요일 시작
    if group == "month":
        return d.replace(day=1)
    return d


def _bucket_keys(start: date, end: date, group: Group) -> list[date]:
    keys, cur = [], _bucket(start, group)
    while cur <= end:
        keys.append(cur)
        if group == "day":
            cur += timedelta(days=1)
        elif group == "week":
            cur += timedelta(days=7)
        else:
            cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    return keys


def resolve_period(db: Session, days: int | None, end: date) -> date:
    """조회 시작일. days=None(전체)이면 첫 기록일."""
    if days:
        return end - timedelta(days=days - 1)
    firsts = [db.scalar(select(func.min(DailyLearning.date))),
              db.scalar(select(func.min(Word.created_at))),
              db.scalar(select(func.min(QuizResult.answered_at)))]
    firsts = [f.date() if isinstance(f, datetime) else f for f in firsts if f]
    return min(firsts) if firsts else end


def pick_group(start: date, end: date, group: Group) -> Group:
    n = (end - start).days + 1
    if group == "day" and n > MAX_DAY_BUCKETS:
        group = "week"
    if group == "week" and n / 7 > MAX_WEEK_BUCKETS:
        group = "month"
    return group


def overview(db: Session, *, days: int | None = 30, group: Group = "day", today: date | None = None) -> dict:
    today = today or date.today()
    end = today
    start = resolve_period(db, days, end)
    group = pick_group(start, end, group)
    t0, t1 = datetime.combine(start, time.min), datetime.combine(end, time.max)
    keys = _bucket_keys(start, end, group)

    # ── 학습량·학습 시간 (daily_learning 실제 행만)
    rows = db.scalars(select(DailyLearning).where(DailyLearning.date >= start, DailyLearning.date <= end)
                      .order_by(DailyLearning.date)).all()
    act: dict[date, dict] = {k: dict(new_words=0, reviewed_words=0, quiz_questions=0, quiz_correct=0,
                                     listening=0, study_seconds=0, added_words=0, answers=0, correct=0) for k in keys}
    for r in rows:
        b = act[_bucket(r.date, group)]
        b["new_words"] += r.new_words or 0
        b["reviewed_words"] += r.reviewed_words or 0
        b["quiz_questions"] += r.quiz_questions or 0
        b["quiz_correct"] += r.quiz_correct or 0
        b["listening"] += r.listening_questions or 0
        b["study_seconds"] += r.study_seconds or 0

    # ── 날짜별 신규 등록 (words.created_at — 가져오기·스캔·노래 저장 포함)
    for (created,) in db.execute(select(Word.created_at).where(Word.created_at >= t0, Word.created_at <= t1)):
        act[_bucket(created.date(), group)]["added_words"] += 1

    # ── 정답률 변화: 퀴즈 답 + 플래시카드 평가('다시'=오답, 나머지=정답)
    quiz_rows = db.execute(select(QuizResult.answered_at, QuizResult.is_correct, QuizResult.question_type, QuizResult.word_id)
                           .where(QuizResult.answered_at >= t0, QuizResult.answered_at <= t1)).all()
    for at, ok, _qt, _wid in quiz_rows:
        b = act[_bucket(at.date(), group)]
        b["answers"] += 1
        b["correct"] += 1 if ok else 0
    flash = db.execute(select(ReviewLog.reviewed_at, ReviewLog.rating)
                       .where(ReviewLog.reviewed_at >= t0, ReviewLog.reviewed_at <= t1, ReviewLog.mode.like("flash:%"))).all()
    for at, rating in flash:
        b = act[_bucket(at.date(), group)]
        b["answers"] += 1
        b["correct"] += 1 if rating >= 2 else 0

    series = []
    for k in keys:
        b = act[k]
        series.append({
            "key": k.isoformat(), "new_words": b["new_words"], "reviewed_words": b["reviewed_words"],
            "quiz_questions": b["quiz_questions"], "listening": b["listening"], "added_words": b["added_words"],
            "study_minutes": round(b["study_seconds"] / 60, 1), "answers": b["answers"],
            "accuracy": round(b["correct"] / b["answers"], 3) if b["answers"] else None,
        })

    # ── 누적 암기 완료 (스냅샷이 있는 날만)
    mastered_now = db.scalar(select(func.count()).select_from(Word).where(Word.status == "mastered")) or 0
    mastered_points = [{"date": r.date.isoformat(), "mastered": r.mastered_total}
                       for r in rows if r.mastered_total is not None]

    # ── 유형별·품사별 정답률 (기간 내 퀴즈 결과)
    by_type: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for _at, ok, qt, _wid in quiz_rows:
        by_type[qt][0] += 1
        by_type[qt][1] += 1 if ok else 0
    pos_rows = db.execute(
        select(Word.pos, func.count(), func.sum(case((QuizResult.is_correct.is_(True), 1), else_=0)))
        .join(Word, Word.id == QuizResult.word_id)
        .where(QuizResult.answered_at >= t0, QuizResult.answered_at <= t1,
               ~QuizResult.question_type.like(f"{CONJ_PREFIX}%"))
        .group_by(Word.pos)).all()

    # ── 자주 틀리는 단어 (기간 내)
    wrong_rows = db.execute(
        select(QuizResult.word_id, func.count().label("n"))
        .where(QuizResult.answered_at >= t0, QuizResult.answered_at <= t1, QuizResult.is_correct.is_(False),
               QuizResult.word_id.is_not(None))
        .group_by(QuizResult.word_id).order_by(func.count().desc(), QuizResult.word_id).limit(10)).all()
    tries = dict(db.execute(
        select(QuizResult.word_id, func.count()).where(
            QuizResult.answered_at >= t0, QuizResult.answered_at <= t1,
            QuizResult.word_id.in_([w for w, _ in wrong_rows]))
        .group_by(QuizResult.word_id)).all()) if wrong_rows else {}
    wmap = {w.id: w for w in db.scalars(select(Word).where(Word.id.in_([w for w, _ in wrong_rows]))
                                         .options(selectinload(Word.meanings))).all()}
    wrong_rank = [{"word_id": wid, "surface": wmap[wid].surface, "hiragana": wmap[wid].hiragana,
                   "meaning": wmap[wid].meanings[0].meaning if wmap[wid].meanings else None,
                   "wrong": n, "attempts": tries.get(wid, n), "status": wmap[wid].status}
                  for wid, n in wrong_rows if wid in wmap]

    # ── 기간 요약
    active_rows = [r for r in rows if is_active(r)]
    total_seconds = sum(r.study_seconds or 0 for r in rows)
    answers = sum(b["answers"] for b in act.values())
    correct = sum(b["correct"] for b in act.values())

    return {
        "period": {"start": start.isoformat(), "end": end.isoformat(), "days": (end - start).days + 1,
                   "group": group},
        "totals": {
            "studied_days": len(active_rows), "new_words": sum(r.new_words or 0 for r in rows),
            "reviewed_words": sum(r.reviewed_words or 0 for r in rows),
            "quiz_questions": sum(r.quiz_questions or 0 for r in rows),
            "added_words": sum(b["added_words"] for b in act.values()),
            "study_minutes": round(total_seconds / 60, 1),
            "avg_minutes_per_studied_day": round(total_seconds / 60 / len(active_rows), 1) if active_rows else None,
            "answers": answers, "accuracy": round(correct / answers, 3) if answers else None,
        },
        "series": series,
        "mastered": {"now": mastered_now, "points": mastered_points},
        "quiz_types": sorted(({"type": k, "total": v[0], "correct": v[1], "accuracy": round(v[1] / v[0], 3)}
                              for k, v in by_type.items()), key=lambda x: -x["total"]),
        "pos": sorted(({"pos": p or "", "total": n, "correct": int(c or 0), "accuracy": round((c or 0) / n, 3)}
                       for p, n, c in pos_rows if n), key=lambda x: -x["total"]),
        "wrong_rank": wrong_rank,
        "streak": streaks(studied_days(db), today),
        **snapshot(db),
    }


def snapshot(db: Session) -> dict:
    """기간과 무관한 현재 상태: 숙련도 분포·JLPT별 현황·노래별 완료율."""
    status_counts = dict(db.execute(select(Word.status, func.count()).group_by(Word.status)).all())
    jlpt: dict[str, dict] = {}
    for level, status, n in db.execute(select(Word.jlpt_level, Word.status, func.count())
                                       .group_by(Word.jlpt_level, Word.status)).all():
        j = jlpt.setdefault(level or "none", {"level": level or "none", "total": 0, "mastered": 0, "learning": 0, "unlearned": 0})
        j["total"] += n
        if status == "mastered":
            j["mastered"] += n
        elif status == "unlearned":
            j["unlearned"] += n
        else:
            j["learning"] += n
    order = ["N5", "N4", "N3", "N2", "N1", "none"]
    songs = db.scalars(select(Song)).all()
    prog = song_service.song_progress(db, [s.id for s in songs])
    song_list = [{"id": s.id, "title": s.title, "artist": s.artist, **prog[s.id]} for s in songs]
    song_list.sort(key=lambda x: (-x["completion"], -x["word_count"], x["title"]))
    return {
        "status": {k: status_counts.get(k, 0) for k in ("unlearned", "started", "learning", "review_needed", "mastered")},
        "jlpt": [jlpt[k] for k in order if k in jlpt],
        "songs": song_list,
    }


def calendar(db: Session, today: date | None = None, weeks: int = 53) -> dict:
    """잔디 그래프 — 학습한 날만 돌려준다(학습량 = 처음 학습 + 복습 + 퀴즈 문제 수)."""
    today = today or date.today()
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    rows = db.scalars(select(DailyLearning).where(DailyLearning.date >= start, DailyLearning.date <= today)).all()
    days = [{"date": r.date.isoformat(),
             "count": (r.new_words or 0) + (r.reviewed_words or 0) + (r.quiz_questions or 0),
             "minutes": round((r.study_seconds or 0) / 60, 1)}
            for r in sorted(rows, key=lambda r: r.date) if is_active(r)]
    return {"start": start.isoformat(), "end": today.isoformat(), "days": days}
