"""5단계: 활용 규칙·빈칸 채우기·시험 모드·AI 독해·단어 비교 테스트. 실제 API Key를 쓰지 않는다(가짜 AI)."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.service import set_provider_override
from app.models import DailyLearning, QuizSession, Word
from app.nlp import conjugate as cj
from app.services import cloze, compare
from tests.fakes import FakeProvider

WORDS = [
    dict(surface="食べる", hiragana="たべる", pos="verb", verb_group="ichidan", meanings=["먹다"],
         examples=[{"sentence": "毎朝パンを食べます。", "translation": "매일 아침 빵을 먹습니다."}]),
    dict(surface="書く", hiragana="かく", pos="verb", verb_group="godan", meanings=["쓰다"],
         examples=[{"sentence": "手紙を書いた。", "translation": "편지를 썼다."}]),
    dict(surface="行く", hiragana="いく", pos="verb", verb_group="godan", meanings=["가다"]),
    dict(surface="高い", hiragana="たかい", pos="i_adj", meanings=["비싸다", "높다"],
         examples=[{"sentence": "この時計は高いです。", "translation": "이 시계는 비쌉니다."}]),
    dict(surface="静か", hiragana="しずか", pos="na_adj", meanings=["조용하다"]),
    dict(surface="本", hiragana="ほん", pos="noun", meanings=["책"],
         examples=[{"sentence": "本を読みます。", "translation": "책을 읽습니다."}]),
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


def forms(surface, reading, pos, group=None):
    return {f.form_type: f for f in cj.conjugate(surface, reading, pos, group)[1]}


def stored(db, sid):
    db.expire_all()
    return db.get(QuizSession, sid).questions


# ───────────────────────── 활용 규칙 ─────────────────────────

def test_conjugation_rules_by_group():
    f = forms("書く", "かく", "verb", "godan")
    assert f["te"].form == "書いて" and f["nai"].form == "書かない" and f["potential"].form == "書ける"
    assert f["volitional"].form == "書こう" and f["conditional"].form == "書けば" and f["causative"].form == "書かせる"
    f = forms("飲む", "のむ", "verb", "godan")
    assert f["te"].form == "飲んで" and f["ta"].form == "飲んだ"
    f = forms("食べる", "たべる", "verb", "ichidan")
    assert f["masu"].form == "食べます" and f["potential"].form == "食べられる" and f["imperative"].form == "食べろ"
    f = forms("帰る", "かえる", "verb", "godan")  # 모양은 2그룹이지만 1그룹
    assert f["nai"].form == "帰らない" and f["te"].form == "帰って"


def test_conjugation_exceptions():
    f = forms("行く", "いく", "verb", "godan")
    assert f["te"].form == "行って" and f["ta"].form == "行った" and f["te"].irregular
    f = forms("来る", "くる", "verb", "irregular")
    assert f["masu"].form == "来ます" and f["masu"].reading == "きます" and f["nai"].reading == "こない"
    f = forms("する", "する", "verb", "irregular")
    assert f["potential"].form == "できる" and f["te"].form == "して"
    f = forms("勉強する", "べんきょうする", "verb", "irregular")
    assert f["potential"].form == "勉強できる" and f["passive"].form == "勉強される"
    f = forms("ある", "ある", "verb", "godan")
    assert f["nai"].form == "ない" and "potential" not in f and "passive" not in f
    f = forms("いい", "いい", "i_adj")
    assert f["past"].form == "よかった" and f["negative"].form == "よくない"
    f = forms("静か", "しずか", "na_adj")
    assert f["negative"].form == "静かではない" and "静かじゃない" in f["negative"].accepted
    assert f["te"].form == "静かで"


def test_wrong_variants_are_other_group_mistakes():
    wrong = cj.wrong_variants("帰る", "かえる", "verb", "godan", "nai")
    assert "帰ない" in wrong and "帰らない" not in wrong


def test_conjugation_api(client, ids):
    targets = client.get("/api/conjugation/words").json()
    assert {t["surface"] for t in targets} == {"食べる", "書く", "行く", "高い", "静か"}
    t = client.get(f"/api/conjugation/{ids[2]}").json()
    assert t["group"] == "godan" and t["group_rule"] and any(f["form"] == "行って" and f["irregular"] for f in t["forms"])
    assert client.get(f"/api/conjugation/{ids[5]}").status_code == 400  # 명사
    assert client.post(f"/api/conjugation/{ids[0]}/ai-explain").status_code == 503  # AI 꺼짐


def test_conjugation_ai_explain_only_keeps_real_corrections(client, ids, fake_ai):
    fake_ai([{"notes_ko": "1그룹 동사입니다.", "exceptions_ko": ["て형은 行って"],
              "corrections": [{"form_type": "te", "suggested_form": "行って", "reason_ko": "같음"},
                              {"form_type": "nope", "suggested_form": "x", "reason_ko": "없는 형"},
                              {"form_type": "volitional", "suggested_form": "行こう!", "reason_ko": "다름"}]}])
    r = client.post(f"/api/conjugation/{ids[2]}/ai-explain").json()
    assert [c["form_type"] for c in r["corrections"]] == ["volitional"]  # 같은 값·없는 형은 버림
    t = client.get(f"/api/conjugation/{ids[2]}").json()
    assert next(f for f in t["forms"] if f["form_type"] == "volitional")["form"] == "行こう"  # 표는 바뀌지 않음


def test_conj_quiz_does_not_touch_word_mastery(client, ids, db):
    r = client.post("/api/quiz/sessions", json={"types": ["conj_input"], "conj_forms": ["te"],
                                                "scope": {"mode": "all", "word_ids": [ids[1]], "shuffle": False}})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["questions"][0]["prompt"]["text"] == "書く" and "て" in s["questions"][0]["prompt"]["ask"]
    res = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "answer": "かいて"}).json()["result"]
    assert res["is_correct"] and res["explanation"]
    db.expire_all()
    w = db.get(Word, ids[1])
    assert w.study_count == 0 and w.status == "unlearned" and w.review_card is None
    assert db.scalar(select(DailyLearning)).quiz_questions == 1
    wrong = client.post("/api/quiz/sessions", json={"types": ["conj_mc"], "conj_forms": ["nai"],
                                                    "scope": {"mode": "all", "word_ids": [ids[1]]}}).json()
    q = stored(db, wrong["id"])[0]
    res = client.post(f"/api/quiz/sessions/{wrong['id']}/answer",
                      json={"index": 0, "choice": (q["correct_choice"] + 1) % 4}).json()["result"]
    assert not res["is_correct"] and res["error_type"] == "conjugation"
    assert client.post(f"/api/quiz/results/{res['result_id']}/ai-review").status_code in (400, 503)  # 규칙 채점 — AI 검토 안 함
    # 정답 인정으로 바꿔도 단어 통계는 그대로
    assert client.post(f"/api/quiz/results/{res['result_id']}/override", json={"is_correct": True}).status_code == 200
    db.expire_all()
    assert db.get(Word, ids[1]).study_count == 0
    assert db.scalar(select(DailyLearning)).quiz_correct == 2


def test_conj_quiz_rejects_when_no_conjugable_words(client, ids):
    r = client.post("/api/quiz/sessions", json={"types": ["conj_mc"], "scope": {"mode": "all", "word_ids": [ids[5]]}})
    assert r.status_code == 400


# ───────────────────────── 빈칸 채우기 ─────────────────────────

def test_blank_in_sentence_finds_conjugated_form(db, client, ids):
    w = db.get(Word, ids[1])
    b = cloze.blank_in_sentence(w, "手紙を書いた。")
    assert b["blank"] == "手紙を＿＿た。" or b["blank"] == "手紙を＿＿。"
    assert b["answer"] in ("書い", "書いた")
    assert cloze.blank_in_sentence(w, "本を読みます。") is None


def test_cloze_quiz_from_examples(client, ids, db):
    r = client.post("/api/quiz/sessions", json={"types": ["cloze_input"],
                                                "scope": {"mode": "all", "word_ids": [ids[0]]}})
    assert r.status_code == 201, r.text
    q = r.json()["questions"][0]
    assert "＿＿" in q["prompt"]["text"] and q["prompt"]["style"] == "sentence"
    assert "食べ" not in q["prompt"]["text"]
    res = client.post(f"/api/quiz/sessions/{r.json()['id']}/answer", json={"index": 0, "answer": "食べ"}).json()["result"]
    assert res["is_correct"]


def test_cloze_ai_requires_rule_and_ai_verification(client, ids, fake_ai, db):
    """예문이 없는 단어(行く, 静か)는 AI 문장 → 규칙 검사 → AI 검증을 통과해야 출제된다."""
    fake_ai([
        {"items": [
            {"word_id": ids[2], "sentence": "明日、学校に行きます。", "answer_in_sentence": "行き",
             "translation_ko": "내일 학교에 갑니다.", "hint_ko": "이동"},
            {"word_id": ids[4], "sentence": "ここはとてもにぎやかです。", "answer_in_sentence": "静か",  # 문장에 없음 → 규칙 탈락
             "translation_ko": "x", "hint_ko": "x"}]},
        {"items": [{"word_id": ids[2], "fits": True, "unique": True, "reason_ko": "자연스러움"}]},
    ])
    r = client.post("/api/quiz/sessions", json={"types": ["cloze_input"], "cloze_ai": True,
                                                "scope": {"mode": "all", "word_ids": [ids[2], ids[4]]}})
    assert r.status_code == 201, r.text
    s = r.json()
    assert len(s["questions"]) == 1 and s["questions"][0]["prompt"]["text"] == "明日、学校に＿＿ます。"
    assert s["questions"][0]["prompt"]["hint"] == "이동"


def test_cloze_ai_unverified_sentences_dropped(client, ids, fake_ai):
    fake_ai([
        {"items": [{"word_id": ids[2], "sentence": "駅に行きます。", "answer_in_sentence": "行き",
                    "translation_ko": "역에 갑니다.", "hint_ko": None}]},
        {"items": [{"word_id": ids[2], "fits": True, "unique": False, "reason_ko": "来ます도 가능"}]},
    ])
    r = client.post("/api/quiz/sessions", json={"types": ["cloze_input"], "cloze_ai": True,
                                                "scope": {"mode": "all", "word_ids": [ids[2]]}})
    assert r.status_code == 400  # 출제할 문장이 없다


# ───────────────────────── 시험 모드 ─────────────────────────

def make_exam(client, ids, limit=None, types=("mc_meaning",)):
    body = {"types": list(types), "mode": "exam", "scope": {"mode": "all", "word_ids": ids[:4], "shuffle": False}}
    if limit:
        body["time_limit_sec"] = limit
    r = client.post("/api/quiz/sessions", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_exam_hides_results_until_finished(client, ids, db):
    s = make_exam(client, ids, limit=600)
    assert s["mode"] == "exam" and s["deadline"] and s["correct"] is None
    cc = stored(db, s["id"])[0]["correct_choice"]
    r = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "choice": cc}).json()
    assert r["answered"] and r["result"] is None  # 정답 여부를 보여 주지 않음
    view = client.get(f"/api/quiz/sessions/{s['id']}").json()
    assert view["questions"][0]["result"] is None and view["correct"] is None
    assert all(q["choices"] for q in view["questions"])
    done = client.post(f"/api/quiz/sessions/{s['id']}/finish").json()
    assert done["correct"] == 1 and done["questions"][0]["result"]["is_correct"]
    a = done["analysis"]
    assert a["unanswered"] == 3 and a["by_type"][0]["answered"] == 1 and a["by_type"][0]["correct"] == 1
    assert done["questions"][1]["result"] is None and done["questions"][1]["reveal"]["answer"]
    hist = client.get("/api/quiz/sessions", params={"mode": "exam"}).json()
    assert hist[0]["id"] == s["id"] and hist[0]["correct"] == 1
    assert all(h["id"] != s["id"] for h in client.get("/api/quiz/sessions").json())  # 연습 목록과 분리


def test_exam_deadline_auto_finishes(client, ids, db):
    s = make_exam(client, ids, limit=60)
    row = db.get(QuizSession, s["id"])
    row.started_at = datetime.now() - timedelta(seconds=120)
    db.commit()
    r = client.post(f"/api/quiz/sessions/{s['id']}/answer", json={"index": 0, "choice": 0})
    assert r.status_code == 400 and "시간" in r.json()["detail"]
    db.expire_all()
    assert db.get(QuizSession, s["id"]).finished_at is not None  # 자동 종료가 저장됨
    view = client.get(f"/api/quiz/sessions/{s['id']}").json()
    assert view["finished_at"] and view["analysis"]["unanswered"] == 4


def test_exam_time_limit_validation(client, ids):
    r = client.post("/api/quiz/sessions", json={"types": ["mc_meaning"], "mode": "exam", "time_limit_sec": 5,
                                                "scope": {"mode": "all"}})
    assert r.status_code == 422


# ───────────────────────── AI 독해 ─────────────────────────

READING = {
    "title": "朝ご飯",
    "body": "私は毎朝パンを食べます。\n今日は手紙を書きました。とても静かな朝でした。",
    "translation_ko": "나는 매일 아침 빵을 먹습니다. 오늘은 편지를 썼습니다. 아주 조용한 아침이었습니다.",
    "used_words": ["食べる", "書く", "静か"],
    "glossary": [{"word": "手紙", "reading": "てがみ", "meaning_ko": "편지"},
                 {"word": "宇宙", "reading": "うちゅう", "meaning_ko": "우주"}],  # 지문에 없음 → 버림
    "comprehension": [
        {"question_ko": "오늘 아침에 무엇을 했나요?", "choices_ko": ["편지를 썼다", "달렸다", "잤다", "노래했다"],
         "answer_index": 0, "explanation_ko": "手紙を書きました"},
        {"question_ko": "보기가 부족", "choices_ko": ["a", "b"], "answer_index": 0, "explanation_ko": ""}],
    "cloze": [
        {"sentence": "私は毎朝パンを食べます。", "answer": "食べ", "choices": ["食べ", "飲み", "書き", "行き"],
         "explanation_ko": "빵은 먹는다"},
        {"sentence": "지문에 없는 문장", "answer": "x", "choices": ["x", "y", "z", "w"], "explanation_ko": ""}],
}


def test_reading_requires_ai(client, ids):
    assert client.post("/api/reading", json={}).status_code == 503
    assert client.get("/api/reading").json()["items"] == []


def test_reading_generate_validate_and_link(client, ids, fake_ai, db):
    p = fake_ai([READING])
    r = client.post("/api/reading", json={"level": "N5", "topic": "food", "word_count": 3,
                                          "word_ids": [ids[0], ids[1], ids[4]]})
    assert r.status_code == 201, r.text
    v = r.json()
    assert "食べる" in p.calls[0]["prompt"] and "N5" in p.calls[0]["prompt"]
    assert set(v["target_word_ids"]) == {ids[0], ids[1], ids[4]}
    assert len(v["comprehension"]) == 1 and len(v["cloze"]) == 1
    assert v["cloze"][0]["sentence"] == "私は毎朝パンを＿＿ます。" and v["cloze"][0]["choices"][v["cloze"][0]["answer"]] == "食べ"
    assert "手紙" in v["glossary"] and "宇宙" not in v["glossary"]
    assert v["report"]["dropped_questions"] == 2
    # 후리가나·단어장 연결 (규칙)
    toks = v["tokens"]
    assert "".join(t["s"] for t in toks) == READING["body"]
    tegami = next(t for t in toks if t["s"] == "手紙")
    assert tegami["r"] == "てがみ" and "w" not in tegami
    taberu = next(t for t in toks if t.get("l") == "食べる")
    assert taberu["w"] == ids[0] and str(ids[0]) in {str(k) for k in v["words"]}
    # 모르는 단어 저장 → 다시 열면 단어장 단어로 강조
    s = client.post(f"/api/reading/{v['id']}/words", json={"lemma": "手紙", "reading": "てがみ", "pos": "noun",
                                                           "meaning": "편지", "meaning_origin": "ai",
                                                           "context": "今日は手紙を書きました。"}).json()
    assert s["created"] is True
    again = client.post(f"/api/reading/{v['id']}/words", json={"lemma": "手紙", "reading": "てがみ", "pos": "noun"}).json()
    assert again["created"] is False and again["word_id"] == s["word_id"]
    w = client.get(f"/api/words/{s['word_id']}").json()
    assert any(src["kind"] == "reading" for src in w["sources"])
    v2 = client.get(f"/api/reading/{v['id']}").json()
    assert next(t for t in v2["tokens"] if t["s"] == "手紙")["w"] == s["word_id"] and v2["last_read_at"]
    assert client.get("/api/reading").json()["items"][0]["id"] == v["id"]
    assert client.delete(f"/api/reading/{v['id']}").status_code == 204
    assert client.get(f"/api/reading/{v['id']}").status_code == 404
    assert client.get(f"/api/words/{s['word_id']}").status_code == 200  # 지문을 지워도 저장한 단어는 남음


def test_reading_picks_weak_words_first(db, client, ids):
    from app.services import reading
    db.get(Word, ids[3]).status = "review_needed"
    db.get(Word, ids[2]).status = "learning"
    db.get(Word, ids[5]).status = "mastered"
    db.commit()
    got = reading.pick_words(db, count=2)
    assert [w.id for w in got] == [ids[3], ids[2]]


# ───────────────────────── 단어 비교 ─────────────────────────

COMPARE = {
    "words": [
        {"word": "聞く", "reading": "きく", "meaning_ko": "듣다, 묻다", "nuance_ko": "자연스럽게 들림",
         "usage_ko": "소리·질문", "frequency_note_ko": "일상에서 매우 흔합니다. 사용률 87%로 1위입니다.", "formality": "neutral"},
        {"word": "聴く", "reading": "きく", "meaning_ko": "주의 깊게 듣다", "nuance_ko": "의식적으로 듣기",
         "usage_ko": "음악·강의", "frequency_note_ko": "주로 음악과 관련해 씁니다.", "formality": "neutral"},
        {"word": "見る", "reading": "みる", "meaning_ko": "보다"}],  # 비교 대상이 아님 → 버림
    "difference_ko": "聴く는 의식해서 듣는 것.",
    "examples": [{"word": "聴く", "sentence": "音楽を聴きます。", "translation_ko": "음악을 듣습니다."},
                 {"word": "聞く", "sentence": "音楽を楽しむ。", "translation_ko": "단어 없음"}],
    "mistakes_ko": ["음악에 聞く를 써도 틀리지는 않지만 聴く가 더 정확합니다."],
    "quiz": [{"sentence": "クラシック音楽を＿＿のが好きです。", "answer": "聴く", "translation_ko": "", "explanation_ko": "음악 감상"},
             {"sentence": "빈칸 없음", "answer": "聞く"},
             {"sentence": "＿＿ます。", "answer": "見る"}],
}


def test_qualitative_frequency_removes_numbers():
    assert compare.qualitative("일상에서 흔합니다. 사용률 87%로 1위입니다.") == "일상에서 흔합니다."
    assert compare.qualitative("상위 3순위") == compare.NO_FREQ
    assert compare.qualitative("") == compare.NO_FREQ


def test_compare_requires_ai_and_validates(client, ids, fake_ai):
    assert client.post("/api/compare", json={"words": ["聞く", "聴く"]}).status_code == 503
    assert client.post("/api/compare", json={"words": ["聞く"]}).status_code == 422
    p = fake_ai([COMPARE])
    r = client.post("/api/compare", json={"words": ["聴く", "聞く"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [w["word"] for w in out["words"]] == ["聴く", "聞く"]
    kiku = next(w for w in out["words"] if w["word"] == "聞く")
    assert "87" not in kiku["frequency_note_ko"] and "흔합니다" in kiku["frequency_note_ko"]
    assert [e["sentence"] for e in out["examples"]] == ["音楽を聴きます。"]
    assert len(out["quiz"]) == 1 and out["quiz"][0]["choices"][out["quiz"][0]["answer"]] == "聴く"
    # 순서만 바꾼 같은 묶음은 캐시 사용 (AI 호출 없음)
    again = client.post("/api/compare", json={"words": ["聞く", "聴く"]}).json()
    assert again["cached"] is True and not p.responses
    sug = client.get("/api/compare/suggestions").json()
    assert sorted(sug["history"][0]["words"]) == ["聞く", "聴く"]
    assert any(set(x["words"]) == {"見る", "観る", "診る"} for x in sug["presets"])
    re = client.post("/api/compare/cached", json={"words": ["聴く", "聞く"]}).json()
    assert "87" not in re["words"][1]["frequency_note_ko"]


def test_compare_suggestions_from_wordbook(client, ids, db):
    add(client, dict(surface="聴く", hiragana="きく", pos="verb", meanings=["듣다"]))
    add(client, dict(surface="聞く", hiragana="きく", pos="verb", meanings=["듣다"]))
    sug = client.get("/api/compare/suggestions").json()["from_wordbook"]
    assert any(set(g["words"]) == {"聞く", "聴く"} for g in sug)
