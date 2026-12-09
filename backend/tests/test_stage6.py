"""6단계: 대시보드·목표·통계·가져오기/내보내기·백업/복구·초기화 테스트. 임시 DB·임시 백업 폴더만 쓴다."""
import csv
import io
import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect, select, text

from app.models import DailyLearning, QuizResult, ReviewCard, ReviewLog, Word, Wordbook
from app.services import backup, dashboard, stats


def add(client, surface, hiragana=None, meanings=(), pos=None, **kw):
    body = {"surface": surface, "hiragana": hiragana, "pos": pos, "meanings": [{"meaning": m} for m in meanings], **kw}
    r = client.post("/api/words", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture(autouse=True)
def tmp_backups(tmp_path, monkeypatch):
    d = tmp_path / "backups"
    d.mkdir()
    monkeypatch.setattr(backup, "backup_dir", lambda: d)
    return d


def rows(db):
    db.expire_all()
    return db.scalars(select(DailyLearning)).all()


# ───────────────────────── 연속 학습·대시보드 ─────────────────────────

def test_streaks_counts_today_or_yesterday_and_longest():
    t = date(2026, 12, 8)
    days = [t - timedelta(days=d) for d in (10, 9, 8, 7, 2, 1)]
    s = stats.streaks(sorted(days), t)
    assert s["current"] == 2 and s["longest"] == 4 and s["studied_today"] is False  # 어제까지 이어짐
    assert stats.streaks(sorted(days), t + timedelta(days=1))["current"] == 0      # 하루 쉬면 끊김
    assert stats.streaks([], t) == {"current": 0, "longest": 0, "studied_today": False, "last_studied": None}


def test_plan_reviews_first_and_pauses_new_on_backlog():
    goals = {"goal_new_words": 10, "goal_review_words": 30, "goal_listening": 10, "goal_minutes": 20}
    base = {"today": {"new_words": 4, "reviewed_words": 0}, "new_available": 50}
    p = dashboard.plan({**base, "due_now": 12}, goals)
    assert p == {"review": 12, "new": 6, "total": 18, "backlog": False, "note": None}
    p = dashboard.plan({**base, "due_now": 61}, goals)  # 목표의 2배 초과
    assert p["new"] == 0 and p["backlog"] and p["review"] == 30 and "신규 학습은 쉬어" in p["note"]


def test_dashboard_without_study_creates_no_records(client, db):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    before = len(rows(db))  # 단어 등록 기록(added_words)만 있음
    d = client.get("/api/dashboard").json()
    assert d["total_words"] == 1 and d["unlearned_words"] == 1 and d["added_today"] == 1
    assert d["streak"]["current"] == 0 and d["studied_today"] == 0
    assert d["plan"]["new"] == 1 and d["recommended"][0]["reason"] == "신규"
    assert [g["key"] for g in d["goals"]] == ["new", "review", "listening", "minutes"]
    assert d["goal_rate"] == 0
    assert len(rows(db)) == before
    assert all(not stats.is_active(r) for r in rows(db))


def test_dashboard_after_study_goals_streak_and_due_first(client, db):
    a = add(client, "猫", "ねこ", ["고양이"], "noun")
    b = add(client, "犬", "いぬ", ["개"], "noun")
    client.put("/api/settings", json={"goal_new_words": 4, "goal_minutes": 0})
    r = client.post("/api/study/review", json={"word_id": a, "rating": 3, "elapsed_ms": 30000})
    assert r.status_code == 200
    # a 를 복습 예정(기한 지남)으로 만든다
    rc = db.scalar(select(ReviewCard).where(ReviewCard.word_id == a))
    rc.due = datetime.now() - timedelta(hours=1)
    db.commit()
    d = client.get("/api/dashboard").json()
    assert d["studied_today"] == 1 and d["streak"]["current"] == 1 and d["streak"]["studied_today"]
    g = {x["key"]: x for x in d["goals"]}
    assert g["new"]["done"] == 1 and g["new"]["target"] == 4 and g["new"]["rate"] == 0.25
    assert g["minutes"]["rate"] is None  # 목표 0 = 계산에서 제외
    assert d["recommended"][0]["id"] == a and d["recommended"][0]["reason"] == "복습 예정"
    assert d["recommended"][1]["id"] == b and d["recommended"][1]["reason"] == "신규"
    assert rows(db)[0].mastered_total == 0  # 학습한 날 스냅샷 기록


def test_dashboard_recent_song_from_studied_song_words(client, db):
    s = client.post("/api/songs", json={"title": "テスト曲", "artist": "A"}).json()
    r = client.post(f"/api/songs/{s['id']}/save", json={
        "items": [{"key": "k1", "lemma": "空", "surface": "空", "reading": "そら", "pos": "noun", "meaning": "하늘",
                   "meaning_origin": "user", "occurrences": 2, "surface_forms": ["空"], "action": "new"}],
        "summary": {"total_tokens": 2, "unique_words": 1}, "lyrics_source": "paste"})
    assert r.status_code == 200, r.text
    wid = r.json()["results"][0]["word_id"]
    assert client.get("/api/dashboard").json()["recent_songs"] == []  # 학습 전에는 없음
    client.post("/api/study/review", json={"word_id": wid, "rating": 3})
    songs = client.get("/api/dashboard").json()["recent_songs"]
    assert songs[0]["title"] == "テスト曲" and songs[0]["word_count"] == 1


# ───────────────────────── 통계 ─────────────────────────

def test_stats_fills_empty_buckets_in_response_only(client, db):
    a = add(client, "猫", "ねこ", ["고양이"], "noun")
    client.post("/api/study/review", json={"word_id": a, "rating": 1, "elapsed_ms": 5000})
    client.post("/api/study/review", json={"word_id": a, "rating": 3, "elapsed_ms": 5000})
    n_rows = len(rows(db))
    st = client.get("/api/stats?days=7").json()
    assert len(st["series"]) == 7 and st["period"]["group"] == "day"
    today = st["series"][-1]
    assert today["key"] == date.today().isoformat() and today["answers"] == 2 and today["accuracy"] == 0.5
    assert today["new_words"] == 1 and today["added_words"] == 1
    assert all(x["answers"] == 0 and x["accuracy"] is None for x in st["series"][:-1])
    assert len(rows(db)) == n_rows  # 빈 날짜 행을 DB에 만들지 않는다
    assert st["totals"]["studied_days"] == 1 and st["streak"]["current"] == 1
    assert st["status"]["unlearned"] == 0 and sum(st["status"].values()) == 1
    assert st["mastered"]["points"][0]["date"] == date.today().isoformat()


def test_stats_quiz_type_pos_and_wrong_rank(client, db):
    ids = [add(client, s, h, [m], p) for s, h, m, p in
           [("猫", "ねこ", "고양이", "noun"), ("犬", "いぬ", "개", "noun"), ("食べる", "たべる", "먹다", "verb"),
            ("見る", "みる", "보다", "verb")]]
    now = datetime.now()
    for i, (wid, ok) in enumerate([(ids[0], False), (ids[0], False), (ids[1], True), (ids[2], True), (ids[2], False)]):
        db.add(QuizResult(word_id=wid, question_type="mc_meaning" if i % 2 else "in_meaning", prompt="p",
                          correct_answer="a", is_correct=ok, answered_at=now))
    db.add(QuizResult(word_id=ids[3], question_type="conj_input", prompt="p", correct_answer="a", is_correct=False,
                      answered_at=now))
    db.commit()
    st = client.get("/api/stats?days=30").json()
    pos = {x["pos"]: x for x in st["pos"]}
    assert pos["noun"]["total"] == 3 and pos["noun"]["correct"] == 1
    assert pos["verb"]["total"] == 2  # 활용 문제는 품사별 정답률에서 뺀다
    types = {x["type"]: x for x in st["quiz_types"]}
    assert types["conj_input"]["total"] == 1 and sum(t["total"] for t in st["quiz_types"]) == 6
    assert st["wrong_rank"][0]["surface"] == "猫" and st["wrong_rank"][0]["wrong"] == 2
    assert st["wrong_rank"][0]["attempts"] == 2


def test_stats_period_all_and_auto_group(client, db):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    w = db.scalar(select(Word))
    w.created_at = datetime.now() - timedelta(days=400)
    db.commit()
    st = client.get("/api/stats?days=0&group=day").json()
    assert st["period"]["start"] == (date.today() - timedelta(days=400)).isoformat()
    assert st["period"]["group"] == "week"  # 일별 막대가 너무 많으면 주별로
    assert sum(x["added_words"] for x in st["series"]) == 1
    assert client.get("/api/stats?days=365&group=month").json()["period"]["group"] == "month"


def test_calendar_returns_only_studied_days(client, db):
    db.add(DailyLearning(date=date.today() - timedelta(days=3), new_words=0, reviewed_words=2, added_words=0,
                         quiz_questions=1, quiz_correct=1, listening_questions=0, study_seconds=90))
    db.add(DailyLearning(date=date.today() - timedelta(days=2), new_words=0, reviewed_words=0, added_words=5,
                         quiz_questions=0, quiz_correct=0, listening_questions=0, study_seconds=0))
    db.commit()
    cal = client.get("/api/stats/calendar").json()
    assert cal["days"] == [{"date": (date.today() - timedelta(days=3)).isoformat(), "count": 3, "minutes": 1.5}]
    assert date.fromisoformat(cal["start"]).weekday() == 0


# ───────────────────────── 내보내기 ─────────────────────────

def _seed_export(client):
    wb = client.post("/api/wordbooks", json={"name": "여행"}).json()
    add(client, "食べる", "たべる", ["먹다", "(음식을) 들다"], "verb", jlpt_level="N5", tags=["기초 동사"], wordbook_ids=[wb["id"]],
        examples=[{"sentence": "パンを食べる。", "translation": "빵을 먹다."}], memo="=SUM(A1)")
    add(client, "猫", "ねこ", ["고양이"], "noun", favorite=True)
    return wb["id"]


def test_export_csv_utf8_bom_and_formula_guard(client):
    wb = _seed_export(client)
    r = client.get("/api/export/words?format=csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows_ = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows_[0][:4] == ["표기", "기본형", "읽기", "뜻"]
    first = dict(zip(rows_[0], rows_[1]))
    assert first["표기"] == "食べる" and first["뜻"] == "먹다; (음식을) 들다" and first["품사"] == "동사"
    assert first["메모"] == "'=SUM(A1)" and first["단어장"] == "여행" and first["예문 해석"] == "빵을 먹다."
    only = client.get(f"/api/export/words?format=csv&wordbook_id={wb}").content.decode("utf-8-sig")
    assert "食べる" in only and "猫" not in only
    assert client.get("/api/export/words?wordbook_id=999").status_code == 404


def test_export_anki_headers_and_escaping(client):
    add(client, "<b>", None, ["태그 & 기호"], "noun", tags=["my tag"], jlpt_level="N3")
    body = client.get("/api/export/words?format=anki").content.decode("utf-8")
    assert not body.startswith("﻿")
    lines = body.splitlines()
    assert lines[:4] == ["#separator:Comma", "#html:true", "#columns:Front,Reading,Meaning,Example,Tags", "#tags column:5"]
    row = next(csv.reader([lines[4]]))
    assert row[0] == "&lt;b&gt;" and row[2] == "태그 &amp; 기호"
    assert row[4].split() == ["my_tag", "JLPT_N3_추정", "kotoba-note"]


def test_json_roundtrip_into_fresh_db(client, tmp_path):
    _seed_export(client)
    raw = client.get("/api/export/words?format=json").content
    doc = json.loads(raw)
    assert doc["format"] == "kotoba-note.words" and doc["count"] == 2
    # 같은 DB에 다시 가져오면 모두 중복으로 판정되어 새로 만들지 않는다
    pv = client.post("/api/import/preview", files={"file": ("w.json", raw, "application/json")}).json()
    assert pv["counts"] == {"new": 0, "duplicate": 2, "in_file": 0, "invalid": 0}
    res = client.post("/api/import/commit", files={"file": ("w.json", raw)}, data={"duplicate_action": "merge"}).json()
    assert res["created"] == 0 and res["merged"] == 2
    assert client.get("/api/words").json()["total"] == 2


# ───────────────────────── 가져오기 ─────────────────────────

CSV_TEXT = (
    "단어,읽는법,뜻,품사,JLPT,예문,해석,태그,단어장,알수없는열\n"
    "水,みず,물,명사,5,水を飲む。,물을 마시다.,기초; 음식,가져온 단어장,x\n"
    ",,빈 표기,,,,,,,\n"
    "水,みず,생수,명사,,,,,,\n"            # 파일 안 중복 → 합침
    "猫,ねこ,고양이 (중복),noun,N9,,,,,\n"  # JLPT 값 오류
    "猫,ねこ,야옹이,noun,,,,,,\n"            # 기존 단어와 중복
    "'=1+1,,수식,,,,,,,\n"
)


def test_import_preview_changes_nothing_and_classifies(client, db):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    pv = client.post("/api/import/preview", files={"file": ("a.csv", CSV_TEXT.encode("utf-8"))}).json()
    assert pv["format"] == "csv" and pv["encoding"] == "UTF-8"
    assert pv["ignored_columns"] == ["알수없는열"]
    st = [x["status"] for x in pv["items"]]
    assert st == ["new", "invalid", "in_file", "invalid", "duplicate", "new"]
    assert pv["items"][5]["surface"] == "=1+1"  # 내보낼 때 붙인 ' 를 뗀다
    assert "JLPT" in pv["items"][3]["message"] or "jlpt" in pv["items"][3]["message"]
    assert client.get("/api/words").json()["total"] == 1
    assert client.get("/api/wordbooks").json() == []


def test_import_commit_merge_creates_wordbooks_and_source(client, db):
    cat = add(client, "猫", "ねこ", ["고양이"], "noun")
    res = client.post("/api/import/commit", files={"file": ("a.csv", CSV_TEXT.encode("utf-8"))},
                      data={"duplicate_action": "merge", "new_wordbook_name": "6단계 가져오기"}).json()
    assert (res["created"], res["merged"], res["skipped"], res["invalid"]) == (2, 2, 0, 2)
    assert {e["line"] for e in res["errors"]} == {3, 5}
    words = {w["surface"]: w for w in client.get("/api/words?page_size=50").json()["items"]}
    assert set(words) == {"猫", "水", "=1+1"}
    water = client.get(f"/api/words/{words['水']['id']}").json()
    assert water["meanings"] == ["물", "생수"]
    assert water["jlpt_level"] == "N5" and water["examples"][0]["translation"] == "물을 마시다."
    assert water["field_origins"]["hiragana"] == "import" and water["meaning_details"][0]["origin"] == "import"
    assert {t["name"] for t in water["tags"]} == {"기초", "음식"}
    assert [s["kind"] for s in water["sources"]] == ["import"]
    cat_detail = client.get(f"/api/words/{cat}").json()
    assert cat_detail["meanings"] == ["고양이", "야옹이"]  # 기존 값은 바꾸지 않고 뜻만 추가
    books = {b["name"]: b["word_count"] for b in client.get("/api/wordbooks").json()}
    assert books == {"6단계 가져오기": 3, "가져온 단어장": 1}
    assert client.get("/api/words?page_size=50").json()["total"] == 3


def test_import_skip_mode_and_cp949_and_tsv(client):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    tsv = "표기\t읽기\t뜻\n猫\tねこ\t야옹이\n犬\tいぬ\t개\n"
    res = client.post("/api/import/commit", files={"file": ("k.txt", tsv.encode("cp949"))},
                      data={"duplicate_action": "skip", "use_file_wordbooks": "false"}).json()
    assert (res["created"], res["skipped"]) == (1, 1)
    pv = client.post("/api/import/preview", files={"file": ("k.txt", tsv.encode("cp949"))}).json()
    assert pv["encoding"].startswith("CP949")
    cat = [w for w in client.get("/api/words").json()["items"] if w["surface"] == "猫"][0]
    assert cat["meanings"] == ["고양이"]


def test_import_rejects_bad_files(client):
    def pv(name, raw):
        return client.post("/api/import/preview", files={"file": (name, raw)})
    assert pv("a.csv", b"").status_code == 400
    r = pv("a.csv", "읽기,뜻\nねこ,고양이\n".encode())
    assert r.status_code == 400 and "표기" in r.json()["detail"]
    assert pv("a.json", b"{bad json").status_code == 400
    assert pv("a.json", b'{"items": 1}').status_code == 400
    big = b"surface\n" + b"x\n" * (6 * 1024 * 1024 // 2)
    assert pv("big.csv", big).status_code in (400, 413)


def test_anki_export_reimports(client):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    raw = client.get("/api/export/words?format=anki").content
    pv = client.post("/api/import/preview", files={"file": ("anki.csv", raw)}).json()
    assert pv["counts"]["duplicate"] == 1 and pv["items"][0]["surface"] == "猫"


# ───────────────────────── 백업·복구 ─────────────────────────

def test_backup_create_list_download_delete(client, tmp_backups):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    b = client.post("/api/backups").json()
    assert b["kind"] == "manual" and (tmp_backups / b["name"]).exists()
    lst = client.get("/api/backups").json()
    assert lst["supported"] and [x["name"] for x in lst["items"]] == [b["name"]]
    dl = client.get(f"/api/backups/{b['name']}")
    assert dl.status_code == 200 and dl.content[:16] == backup.SQLITE_MAGIC
    for bad in ("..%2Fkotoba.db", "evil.db", "manual-1.db"):
        assert client.get(f"/api/backups/{bad}").status_code in (400, 404)
    assert client.delete(f"/api/backups/{b['name']}").status_code == 204
    assert client.get("/api/backups").json()["items"] == []


def test_restore_requires_confirm_and_restores(client, tmp_backups):
    add(client, "猫", "ねこ", ["고양이"], "noun")
    b = client.post("/api/backups").json()
    add(client, "犬", "いぬ", ["개"], "noun")
    r = client.post(f"/api/backups/{b['name']}/restore", json={"confirm": "아니오"})
    assert r.status_code == 400
    assert client.get("/api/words").json()["total"] == 2
    r = client.post(f"/api/backups/{b['name']}/restore", json={"confirm": "복구"})
    assert r.status_code == 200, r.text
    assert r.json()["restored_words"] == 1 and r.json()["pre_restore_backup"].startswith("pre-restore-")
    assert [w["surface"] for w in client.get("/api/words").json()["items"]] == ["猫"]
    # 복구 전 자동 백업으로 되돌릴 수 있다
    r = client.post(f"/api/backups/{r.json()['pre_restore_backup']}/restore", json={"confirm": "복구"})
    assert client.get("/api/words").json()["total"] == 2


def test_upload_backup_validates(client, tmp_backups, tmp_path):
    r = client.post("/api/backups/upload", files={"file": ("x.db", b"not sqlite at all")})
    assert r.status_code == 400 and "백업 파일" in r.json()["detail"]
    other = tmp_path / "other.db"
    eng = create_engine(f"sqlite:///{other.as_posix()}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE foo (id INTEGER)"))
    eng.dispose()
    r = client.post("/api/backups/upload", files={"file": ("o.db", other.read_bytes())})
    assert r.status_code == 400 and "단어 테이블" in r.json()["detail"]
    assert list(tmp_backups.iterdir()) == []  # 잘못된 파일은 남기지 않는다
    add(client, "猫", "ねこ", ["고양이"], "noun")
    good = client.get(f"/api/backups/{client.post('/api/backups').json()['name']}").content
    add(client, "犬", "いぬ", ["개"], "noun")
    r = client.post("/api/backups/upload", files={"file": ("g.db", good)}, data={"restore_now": "true", "confirm": "복구"})
    assert r.status_code == 200, r.text
    assert client.get("/api/words").json()["total"] == 1


def test_restore_old_schema_backup_is_upgraded(client, tmp_backups, tmp_path):
    """이전 스키마 버전(6단계 열 없음)의 백업도 복구 시 업그레이드된다."""
    from alembic import command
    from app.migrate import alembic_config
    old = tmp_path / "old.db"
    url = f"sqlite:///{old.as_posix()}"
    cfg = alembic_config(url)
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "25aa65894d63")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO words (surface, lemma, pos, favorite, sense_group, lemma_norm, reading_norm, status,"
                       " proficiency, study_count, correct_count, wrong_count, streak, field_origins, user_edited, extra,"
                       " created_at, updated_at)"
                       " VALUES ('古','古','noun',0,0,'古','ふる','unlearned',0,0,0,0,0,'{}','[]','{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        c.execute(text("INSERT INTO daily_learning (date, new_words, reviewed_words, added_words, quiz_questions,"
                       " quiz_correct, listening_questions, study_seconds) VALUES ('2026-12-01',1,0,0,0,0,0,60)"))
        assert "mastered_total" not in {x["name"] for x in inspect(eng).get_columns("daily_learning")}
    eng.dispose()
    r = client.post("/api/backups/upload", files={"file": ("old.db", old.read_bytes())},
                    data={"restore_now": "true", "confirm": "복구"})
    assert r.status_code == 200, r.text
    assert [w["surface"] for w in client.get("/api/words").json()["items"]] == ["古"]
    st = client.get("/api/stats?days=0").json()
    assert st["totals"]["study_minutes"] == 1.0 and st["mastered"]["points"] == []  # 과거 값은 추정해 채우지 않음


# ───────────────────────── 초기화 ─────────────────────────

def _studied(client, db):
    wb = client.post("/api/wordbooks", json={"name": "책"}).json()
    a = add(client, "猫", "ねこ", ["고양이"], "noun", wordbook_ids=[wb["id"]], tags=["동물"])
    client.post("/api/study/review", json={"word_id": a, "rating": 3, "elapsed_ms": 1000})
    q = client.post("/api/quiz/sessions", json={"scope": {"mode": "all"}, "types": ["in_meaning"]}).json()
    client.post(f"/api/quiz/sessions/{q['id']}/answer", json={"index": 0, "answer": "고양이"})
    return a


def test_reset_requires_exact_phrase(client, db):
    _studied(client, db)
    for path in ("/api/reset/words", "/api/reset/learning"):
        assert client.post(path, json={"confirm": "초기화"}).status_code == 400
        assert client.post(path, json={}).status_code == 400
    assert client.get("/api/words").json()["total"] == 1
    db.expire_all()
    assert db.scalar(select(ReviewLog)) is not None


def test_reset_learning_keeps_words(client, db, tmp_backups):
    a = _studied(client, db)
    r = client.post("/api/reset/learning", json={"confirm": "학습 기록 초기화"})
    assert r.status_code == 200 and r.json()["pre_reset_backup"].startswith("pre-reset-")
    assert (tmp_backups / r.json()["pre_reset_backup"]).exists()
    db.expire_all()
    w = db.get(Word, a)
    assert (w.status, w.study_count, w.wrong_count, w.streak, w.last_studied_at) == ("unlearned", 0, 0, 0, None)
    for m in (ReviewCard, ReviewLog, QuizResult, DailyLearning):
        assert db.scalar(select(m)) is None
    assert client.get("/api/wordbooks").json()[0]["word_count"] == 1
    assert client.get("/api/tags").json()[0]["name"] == "동물"


def test_reset_words_keeps_settings_and_daily(client, db):
    _studied(client, db)
    client.put("/api/settings", json={"goal_new_words": 7})
    r = client.post("/api/reset/words", json={"confirm": "단어장 초기화"})
    assert r.status_code == 200 and r.json()["deleted_words"] == 1
    assert client.get("/api/words").json()["total"] == 0
    assert client.get("/api/wordbooks").json() == [] and client.get("/api/tags").json() == []
    assert client.get("/api/settings").json()["goal_new_words"] == 7
    db.expire_all()
    assert db.scalar(select(DailyLearning)) is not None  # 날짜별 학습량은 학습 기록 초기화로 따로 지운다
    assert db.scalar(select(Wordbook)) is None
    assert client.get("/api/dashboard").status_code == 200


def test_migration_from_initial_adds_snapshot_column(tmp_path):
    from alembic import command
    from app.migrate import alembic_config
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    cfg = alembic_config(url)
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "25aa65894d63")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO daily_learning (date, new_words, reviewed_words, added_words, quiz_questions,"
                       " quiz_correct, listening_questions, study_seconds) VALUES ('2026-12-01',1,2,3,4,5,6,7)"))
    command.upgrade(cfg, "head")
    with eng.connect() as c:
        row = c.execute(text("SELECT reviewed_words, mastered_total FROM daily_learning")).one()
    assert tuple(row) == (2, None)
    eng.dispose()
