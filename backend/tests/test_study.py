"""4단계: FSRS 일정 계산·숙련도·플래시카드·퀴즈·오답 노트 테스트. 실제 API Key를 쓰지 않는다."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.service import set_provider_override
from app.models import DailyLearning, QuizResult, ReviewCard, ReviewLog, Word
from app.services import mastery
from app.services.answer_check import check, check_ja, check_ko
from app.srs import scheduler as srs
from tests.fakes import FakeProvider

NOW = datetime(2026, 12, 8, 9, 0, 0)

WORDS = [
    dict(surface="食べる", hiragana="たべる", pos="verb", jlpt_level="N5", meanings=["먹다"],
         examples=[{"sentence": "毎朝パンを食べます。", "translation": "매일 아침 빵을 먹습니다."}]),
    dict(surface="飲む", hiragana="のむ", pos="verb", jlpt_level="N5", meanings=["마시다"]),
    dict(surface="行く", hiragana="いく", pos="verb", jlpt_level="N5", meanings=["가다"]),
    dict(surface="見る", hiragana="みる", pos="verb", jlpt_level="N5", meanings=["보다"]),
    dict(surface="書く", hiragana="かく", pos="verb", jlpt_level="N5", meanings=["쓰다(글을)"]),
    dict(surface="食う", hiragana="くう", pos="verb", jlpt_level="N2", meanings=["먹다"]),  # 食べる 와 같은 뜻
]


def add(client, w):
    body = {**w, "meanings": [{"meaning": m} for m in w.get("meanings", [])]}
    r = client.post("/api/words", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture()
def ids(client):
    return [add(client, w) for w in WORDS]


@pytest.fixture()
def fake_ai():
    holder = {}

    def _set(responses):
        p = FakeProvider(responses)
        set_provider_override(p)
        holder["p"] = p
        return p
    yield _set
    set_provider_override(None)


# ───────────────────────── FSRS (UI와 분리된 순수 함수) ─────────────────────────

def test_scheduler_new_card_good_enters_learning():
    c = srs.review(srs.CardState(), srs.GOOD, NOW)
    assert c.state == srs.LEARNING and c.reps == 1 and c.last_rating == srs.GOOD
    assert c.due > NOW and c.last_review == NOW
    assert c.due.tzinfo is None  # DB 저장용 로컬 naive


def test_scheduler_intervals_grow_with_success_and_shrink_on_again():
    c = srs.CardState()
    t = NOW
    intervals = []
    for _ in range(4):
        c = srs.review(c, srs.GOOD, t)
        intervals.append(c.interval_days)
        t = c.due
    assert c.state == srs.REVIEW
    assert intervals[-1] > intervals[-2] > intervals[-3]  # 맞힐수록 간격이 늘어난다
    lapsed = srs.review(c, srs.AGAIN, t)
    assert lapsed.state == srs.RELEARNING and lapsed.lapses == 1
    assert lapsed.interval_days < 1  # 틀리면 곧 다시 복습


def test_scheduler_preview_matches_actual_review():
    c = srs.review(srs.CardState(), srs.GOOD, NOW)
    t = c.due
    prev = srs.preview(c, t)
    for rating in (srs.AGAIN, srs.HARD, srs.GOOD, srs.EASY):
        assert srs.review(c, rating, t).interval_days == prev[rating]
    assert prev[srs.AGAIN] <= prev[srs.HARD] <= prev[srs.GOOD] <= prev[srs.EASY]


def test_scheduler_rejects_bad_rating_and_reports_due():
    with pytest.raises(ValueError):
        srs.review(srs.CardState(), 5, NOW)
    c = srs.review(srs.CardState(), srs.GOOD, NOW)
    assert not srs.is_due(c, NOW) and srs.is_due(c, c.due)
    assert srs.retrievability(srs.CardState(), NOW) is None


# ───────────────────────── 숙련도 판정 ─────────────────────────

CFG = {"mastery_min_streak": 3, "mastery_min_accuracy": 0.8, "mastery_min_interval_days": 21}


def mi(events, total=None, streak=0, gap=0.0, card=None, last=NOW):
    return mastery.MasteryInputs(events=events, total_events=len(events) if total is None else total, streak=streak,
                                 last_studied_at=last, card=card or srs.CardState(), longest_success_gap_days=gap)


def test_status_rules():
    assert mastery.decide_status(mi([]), CFG, NOW) == "unlearned"
    assert mastery.decide_status(mi([True]), CFG, NOW) == "started"
    assert mastery.decide_status(mi([True, True, True]), CFG, NOW) == "learning"
    assert mastery.decide_status(mi([True, True, False]), CFG, NOW) == "review_needed"
    # 많이 봤어도 장기 복습 성공이 없으면 암기 완료가 아니다 (본 횟수만으로 정하지 않음)
    assert mastery.decide_status(mi([True] * 8, streak=8, gap=3), CFG, NOW) == "learning"
    assert mastery.decide_status(mi([True] * 8, streak=8, gap=25), CFG, NOW) == "mastered"
    # 암기 완료 후에도 틀리면 다시 복습 필요로 (고정하지 않음)
    assert mastery.decide_status(mi([True] * 8 + [False], streak=0, gap=25), CFG, NOW) == "review_needed"
    overdue = srs.CardState(state=srs.REVIEW, reps=4, due=NOW - timedelta(days=1), stability=5)
    assert mastery.decide_status(mi([True] * 4, streak=4, gap=5, card=overdue), CFG, NOW) == "review_needed"


def test_proficiency_combines_factors():
    weak = mastery.proficiency_score(mi([True, False, False, True], streak=1), CFG, NOW)
    strong = mastery.proficiency_score(
        mi([True] * 6, streak=6, gap=25, card=srs.CardState(state=srs.REVIEW, reps=6, stability=30)), CFG, NOW)
    stale = mastery.proficiency_score(
        mi([True] * 6, streak=6, gap=25, card=srs.CardState(state=srs.REVIEW, reps=6, stability=30),
           last=NOW - timedelta(days=90)), CFG, NOW)
    assert 0 < weak < stale < strong <= 100
    assert mastery.proficiency_score(mi([]), CFG, NOW) == 0


# ───────────────────────── 정답 비교 ─────────────────────────

def test_answer_check_rules():
    assert check_ja("ﾀﾍﾞﾙ", ["たべる"]) and check_ja(" 食べる。", ["食べる"]) and check_ja("タベル", ["たべる"])
    assert not check_ja("たべ", ["たべる"]) and not check_ja("", ["たべる"])
    assert check_ko("먹다", ["먹다(음식을)"]) and check_ko("마시다", ["먹다, 마시다"]) and check_ko("먹 다", ["먹다"])
    assert not check_ko("먹", ["먹다"])
    assert check("가다", ["いく"], ["가다"]) and check("いく", ["いく"], ["가다"])


# ───────────────────────── 플래시카드 API ─────────────────────────

def test_queue_mixed_puts_due_first_then_new(client, ids, db):
    # 첫 단어를 한 번 학습한 뒤 예정일을 과거로 → 복습 예정
    client.post("/api/study/review", json={"word_id": ids[1], "rating": 3})
    rc = db.scalar(select(ReviewCard).where(ReviewCard.word_id == ids[1]))
    rc.due = datetime.now() - timedelta(hours=1)
    db.commit()
    r = client.post("/api/study/queue", json={"mode": "mixed", "limit": 3, "shuffle": False}).json()
    assert [c["id"] for c in r["cards"]][0] == ids[1]
    assert r["cards"][0]["is_new"] is False and all(c["is_new"] for c in r["cards"][1:])
    due_only = client.post("/api/study/queue", json={"mode": "due"}).json()
    assert [c["id"] for c in due_only["cards"]] == [ids[1]]


def test_card_payload_directions_and_example_blank(client, ids):
    r = client.post("/api/study/queue", json={"mode": "all", "word_ids": [ids[0]], "shuffle": False}).json()
    card = r["cards"][0]
    assert set(card["directions"]) >= {"jp_ko", "ko_jp", "kanji_kana", "kana_kanji", "audio_meaning", "example_word"}
    assert "＿＿" in card["example"]["blank"] and "食べ" not in card["example"]["blank"]
    assert set(card["intervals"]) == {"1", "2", "3", "4"}
    kana = add(client, dict(surface="ありがとう", meanings=["고맙다"]))
    c2 = client.post("/api/study/queue", json={"mode": "all", "word_ids": [kana]}).json()["cards"][0]
    assert "kanji_kana" not in c2["directions"] and "example_word" not in c2["directions"]


def test_review_updates_card_log_daily_and_status(client, ids, db):
    r = client.post("/api/study/review", json={"word_id": ids[0], "rating": 3, "direction": "jp_ko", "elapsed_ms": 4000})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "started" and body["due"] is not None
    w = db.get(Word, ids[0])
    assert w.study_count == 1 and w.correct_count == 1 and w.streak == 1 and w.last_studied_at is not None
    assert db.scalar(select(ReviewLog).where(ReviewLog.word_id == ids[0])).mode == "flash:jp_ko"
    day = db.scalar(select(DailyLearning))
    assert day.new_words == 1 and day.study_seconds == 4
    again = client.post("/api/study/review", json={"word_id": ids[0], "rating": 1}).json()
    assert again["status"] == "review_needed"
    db.expire_all()
    assert db.get(Word, ids[0]).streak == 0 and db.get(Word, ids[0]).wrong_count == 1


def test_review_validation_and_missing_word(client, ids):
    assert client.post("/api/study/review", json={"word_id": ids[0], "rating": 7}).status_code == 422
    assert client.post("/api/study/review", json={"word_id": 99999, "rating": 3}).status_code == 404


def test_queue_scope_filters(client, ids):
    wb = client.post("/api/wordbooks", json={"name": "동사"}).json()["id"]
    client.post("/api/words/bulk", json={"word_ids": ids[:2], "action": "add_to_wordbook", "wordbook_id": wb})
    got = client.post("/api/study/queue", json={"mode": "all", "wordbook_id": wb}).json()
    assert {c["id"] for c in got["cards"]} == set(ids[:2])
    n2 = client.post("/api/study/queue", json={"mode": "all", "jlpt": ["N2"]}).json()
    assert [c["id"] for c in n2["cards"]] == [ids[5]]
    lim = client.post("/api/study/queue", json={"mode": "new", "limit": 2}).json()
    assert lim["total"] == 2


def test_summary_counts_without_creating_fake_records(client, ids, db):
    # 단어 등록 기록(added_words)을 지운 상태에서 요약만 조회 → 일일 기록 행이 생기면 안 된다
    for row in db.scalars(select(DailyLearning)).all():
        db.delete(row)
    db.commit()
    s = client.get("/api/study/summary").json()
    assert s["new_available"] == len(ids) and s["due_now"] == 0
    assert s["today"]["new_words"] == 0
    assert db.scalar(select(DailyLearning)) is None  # 학습하지 않은 날의 기록을 만들지 않는다
    assert len(s["upcoming"]) == 7


def test_refresh_overdue_marks_review_needed(client, ids, db):
    w = db.get(Word, ids[2])
    w.status, w.study_count = "learning", 5
    db.add(ReviewCard(word_id=ids[2], state=srs.REVIEW, reps=5, lapses=0, interval_days=3, stability=3,
                      due=datetime.now() - timedelta(days=2)))
    db.commit()
    client.get("/api/study/summary")
    db.expire_all()
    assert db.get(Word, ids[2]).status == "review_needed"


# ───────────────────────── 퀴즈 ─────────────────────────

def make_quiz(client, types, **scope):
    r = client.post("/api/quiz/sessions", json={"types": types, "scope": {"mode": "all", "shuffle": False, **scope}})
    assert r.status_code == 201, r.text
    return r.json()


def test_quiz_hides_answers_until_answered(client, ids):
    s = make_quiz(client, ["mc_meaning"], word_ids=[ids[0]])
    q = s["questions"][0]
    assert q["kind"] == "mc" and len(q["choices"]) == 4 and q["result"] is None
    assert "correct_choice" not in q and "accepted_ja" not in str(q)


def test_mc_distractors_exclude_same_meaning(client, ids):
    for _ in range(5):
        s = make_quiz(client, ["mc_meaning"], word_ids=[ids[0]])
        choices = s["questions"][0]["choices"]
        assert choices.count("먹다") == 1  # 食う(먹다)는 오답 선택지로 나오지 않는다
    s = make_quiz(client, ["mc_word"], word_ids=[ids[0]])
    assert "食う" not in s["questions"][0]["choices"]


def _correct_choice(db, session_id, index=0):
    from app.models import QuizSession
    return db.get(QuizSession, session_id).questions[index]["correct_choice"]


def test_mc_answer_correct_and_idempotent(client, ids, db):
    s = make_quiz(client, ["mc_meaning"], word_ids=[ids[0]])
    cc = _correct_choice(db, s["id"])
    r = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "choice": cc, "elapsed_ms": 3000}).json()
    assert r["result"]["is_correct"] is True and r["result"]["correct_choice"] == cc
    again = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "choice": (cc + 1) % 4}).json()
    assert again["result"]["is_correct"] is True  # 중복 제출은 무시
    assert len(db.scalars(select(QuizResult)).all()) == 1
    day = db.scalar(select(DailyLearning))
    assert day.quiz_questions == 1 and day.quiz_correct == 1


def test_wrong_answer_goes_to_srs_again_and_mistakes(client, ids, db):
    s = make_quiz(client, ["in_reading"], word_ids=[ids[0]])
    r = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "たべ"}).json()
    res = r["result"]
    assert res["is_correct"] is False and res["error_type"] == "reading" and res["correct_answer"] == "たべる"
    rc = db.scalar(select(ReviewCard).where(ReviewCard.word_id == ids[0]))
    assert rc.last_rating == srs.AGAIN
    m = client.get("/api/mistakes").json()
    assert m[0]["word"]["status"] == "review_needed"  # 방금 틀린 결과가 숙련도에 반영됨
    assert len(m) == 1 and m[0]["word"]["id"] == ids[0] and m[0]["wrong_count"] == 1
    assert m[0]["latest"]["user_answer"] == "たべ" and m[0]["latest"]["correct_answer"] == "たべる"
    assert client.get("/api/mistakes", params={"error_type": "reading"}).json()
    assert client.get("/api/mistakes", params={"error_type": "meaning"}).json() == []


def test_meaning_error_type_left_for_user(client, ids):
    s = make_quiz(client, ["in_meaning"], word_ids=[ids[1]])
    res = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "먹다"}).json()["result"]
    assert res["is_correct"] is False and res["error_type"] is None  # 확실하지 않으면 임의 분류하지 않음
    assert client.get("/api/mistakes", params={"unclassified": True}).json()
    p = client.patch(f"/api/quiz/results/{res['result_id']}", json={"error_type": "confusion"})
    assert p.json()["error_type"] == "confusion"
    assert client.patch(f"/api/quiz/results/{res['result_id']}", json={"error_type": "bogus"}).status_code == 422


def test_input_accepts_multiple_meanings_and_kana_variants(client, ids):
    s = make_quiz(client, ["in_meaning"], word_ids=[ids[4]])
    ok = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "쓰다"}).json()
    assert ok["result"]["is_correct"] is True
    s2 = make_quiz(client, ["in_word"], word_ids=[ids[1]])
    ok2 = client.post(f"/api/quiz/sessions/{s2['id']}/answer", json={"index": 0, "answer": "ノム"}).json()
    assert ok2["result"]["is_correct"] is True
    s3 = make_quiz(client, ["listen_input"], word_ids=[ids[1]])
    assert s3["questions"][0]["prompt"]["audio_text"] == "のむ"
    ok3 = client.post(f"/api/quiz/sessions/{s3['id']}/answer", json={"index": 0, "answer": "마시다"}).json()
    assert ok3["result"]["is_correct"] is True


def test_override_fixes_counts_and_srs(client, ids, db):
    s = make_quiz(client, ["in_meaning"], word_ids=[ids[2]])
    res = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "걷다"}).json()["result"]
    assert res["is_correct"] is False
    o = client.post(f"/api/quiz/results/{res['result_id']}/override", json={"is_correct": True}).json()
    assert o["is_correct"] is True and o["manually_overridden"] is True and o["error_type"] is None
    db.expire_all()
    w = db.get(Word, ids[2])
    assert w.correct_count == 1 and w.wrong_count == 0 and w.streak == 1
    rc = db.scalar(select(ReviewCard).where(ReviewCard.word_id == ids[2]))
    assert rc.last_rating == srs.GOOD  # '다시' 반영을 되돌리고 정답 기준으로 다시 계산
    assert len(db.scalars(select(ReviewLog).where(ReviewLog.word_id == ids[2])).all()) == 1
    assert db.scalar(select(DailyLearning)).quiz_correct == 1
    assert client.get("/api/mistakes").json() == []
    view = client.get(f"/api/quiz/sessions/{s['id']}").json()
    assert view["correct"] == 1 and view["questions"][0]["result"]["manually_overridden"] is True


def test_mc_needs_enough_words(client):
    add(client, WORDS[0])
    add(client, WORDS[1])
    r = client.post("/api/quiz/sessions", json={"types": ["mc_meaning"], "scope": {"mode": "all"}})
    assert r.status_code == 400 and "4개 이상" in r.json()["detail"]
    ok = client.post("/api/quiz/sessions", json={"types": ["mc_meaning", "in_meaning"], "scope": {"mode": "all"}})
    assert ok.status_code == 201 and all(q["type"] == "in_meaning" for q in ok.json()["questions"])


def test_reading_types_skip_kana_only_words(client, ids):
    kana = add(client, dict(surface="ありがとう", meanings=["고맙다"]))
    r = client.post("/api/quiz/sessions", json={"types": ["in_reading"], "scope": {"mode": "all", "word_ids": [kana]}})
    assert r.status_code == 400


def test_finish_and_resume_list(client, ids):
    s = make_quiz(client, ["in_meaning"], word_ids=ids[:3])
    client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "먹다"})
    unfinished = client.get("/api/quiz/sessions", params={"unfinished": True}).json()
    assert unfinished[0]["id"] == s["id"] and unfinished[0]["answered"] == 1
    f = client.post(f"/api/quiz/sessions/{s['id']}/finish").json()
    assert f["finished_at"] is not None and f["answered"] == 1
    assert client.get("/api/quiz/sessions", params={"unfinished": True}).json() == []
    late = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 1, "answer": "마시다"})
    assert late.status_code == 400


def test_weak_words_and_weak_mode(client, ids):
    for _ in range(3):
        s = make_quiz(client, ["in_meaning"], word_ids=[ids[3]])
        client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "듣다"})
    weak = client.get("/api/study/weak").json()
    assert weak and weak[0]["word_id"] == ids[3] and weak[0]["recent_accuracy"] == 0
    q = client.post("/api/study/queue", json={"mode": "weak"}).json()
    assert [c["id"] for c in q["cards"]] == [ids[3]]
    assert client.get("/api/mistakes", params={"weak_only": True}).json()[0]["weak"] is True


def test_ai_review_disabled_and_with_fake_provider(client, ids, fake_ai, db):
    s = make_quiz(client, ["in_meaning"], word_ids=[ids[3]])
    res = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "바라보다"}).json()["result"]
    assert client.post(f"/api/quiz/results/{res['result_id']}/ai-review").status_code == 503
    p = fake_ai([{"verdict": "correct", "explanation_ko": "바라보다는 '보다'와 같은 뜻으로 볼 수 있습니다."}])
    r = client.post(f"/api/quiz/results/{res['result_id']}/ai-review").json()
    assert r["verdict"] == "correct" and "AI 검토" in r["ai_explanation"]
    assert "명령" not in p.calls[0]["prompt"] and "바라보다" in p.calls[0]["prompt"]
    db.expire_all()
    assert db.get(QuizResult, res["result_id"]).is_correct is False  # AI가 채점을 바꾸지 않음 — 사용자가 결정
    cached = client.post(f"/api/quiz/results/{res['result_id']}/ai-review").json()
    assert cached["cached"] is True and not p.responses


def test_ai_review_rejected_for_multiple_choice(client, ids, fake_ai, db):
    fake_ai([])
    s = make_quiz(client, ["mc_meaning"], word_ids=[ids[0]])
    cc = _correct_choice(db, s["id"])
    res = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "choice": (cc + 1) % 4}).json()["result"]
    assert client.post(f"/api/quiz/results/{res['result_id']}/ai-review").status_code == 400


def test_mastery_reached_only_after_long_interval_success(db, client, ids):
    """시간을 앞당겨 가며 FSRS 일정대로 복습 → 21일 이상 간격에서 성공해야 암기 완료."""
    from app.services import study
    word = study.get_word(db, ids[0])
    t = NOW
    statuses = []
    for _ in range(8):
        study.apply_result(db, word, correct=True, rating=srs.GOOD, mode="flash:jp_ko", now=t)
        statuses.append(word.status)
        t = word.review_card.due + timedelta(minutes=1)
    assert statuses[0] == "started" and "mastered" in statuses
    first_mastered = statuses.index("mastered")
    assert first_mastered >= 3
    study.apply_result(db, word, correct=False, rating=srs.AGAIN, mode="flash:jp_ko", now=t)
    assert word.status == "review_needed"
