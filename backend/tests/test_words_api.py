"""단어 저장·수정·삭제, 중복 검사, 복수 의미, 검색·필터·정렬, 일괄 작업."""


def make(client, surface, **kw):
    body = {"surface": surface, **kw}
    r = client.post("/api/words", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_minimal_word(client):
    w = make(client, "猫")
    assert w["surface"] == "猫" and w["lemma"] == "猫"
    assert w["status"] == "unlearned" and w["meanings"] == []
    assert w["sources"][0]["title"] == "직접 추가"


def test_create_full_word_and_get(client):
    w = make(client, "食べる", hiragana="タベル", pos="동사", jlpt_level="5", verb_group="ichidan",
             meanings=[{"meaning": "먹다"}, {"meaning": "먹다 "}, {"meaning": "생계를 꾸리다"}],
             examples=[{"sentence": "ご飯を食べる。", "translation": "밥을 먹다."}],
             relations=[{"relation_type": "synonym", "target_text": "食う"}],
             tags=["음식", "음식", " 기초 "])
    assert w["hiragana"] == "たべる"  # 가타카나 입력 → 히라가나 정규화
    assert w["pos"] == "verb" and w["jlpt_level"] == "N5"
    assert w["meanings"] == ["먹다", "생계를 꾸리다"]  # 중복 뜻 제거
    assert sorted(t["name"] for t in w["tags"]) == ["기초", "음식"]
    got = client.get(f"/api/words/{w['id']}").json()
    assert got["examples"][0]["sentence"] == "ご飯を食べる。"
    assert got["readings"] == ["たべる"]


def test_kana_word_reading_autofill(client):
    w = make(client, "コーヒー")
    assert w["katakana"] == "コーヒー" and w["hiragana"] == "こーひー" and w["kanji"] is None


def test_validation_errors(client):
    r = client.post("/api/words", json={"surface": "   "})
    assert r.status_code == 422 and "일본어 표기" in r.json()["detail"]
    r = client.post("/api/words", json={"surface": "猫", "jlpt_level": "N9"})
    assert r.status_code == 422


def test_update_marks_user_edited_and_preserves(client):
    w = make(client, "見る", hiragana="みる", pos="verb", meanings=[{"meaning": "보다", "origin": "ai"}])
    r = client.patch(f"/api/words/{w['id']}", json={"memo": "자주 씀", "meanings": [{"meaning": "보다"}, {"meaning": "살펴보다"}]})
    assert r.status_code == 200
    d = r.json()
    assert d["memo"] == "자주 씀"
    assert "memo" in d["user_edited"] and "meanings" in d["user_edited"]
    # 같은 뜻 행은 기존 출처(ai)를 유지
    assert d["meaning_details"][0]["origin"] == "ai" and d["meaning_details"][1]["origin"] == "user"
    assert client.patch(f"/api/words/{w['id']}", json={"surface": ""}).status_code == 422


def test_delete_word_cascades(client, db):
    from app.models import WordMeaning
    w = make(client, "犬", meanings=[{"meaning": "개"}], tags=["동물"])
    assert client.delete(f"/api/words/{w['id']}").status_code == 204
    assert client.get(f"/api/words/{w['id']}").status_code == 404
    assert db.query(WordMeaning).count() == 0
    # 태그 자체는 남는다
    assert client.get("/api/tags").json()[0]["word_count"] == 0


def test_duplicate_blocks_same_word(client):
    make(client, "食べる", hiragana="たべる", pos="verb", meanings=[{"meaning": "먹다"}])
    r = client.post("/api/words", json={"surface": "食べる", "hiragana": "たべる", "pos": "동사"})
    assert r.status_code == 409
    m = r.json()["detail"]["matches"][0]
    assert m["match_type"] == "same_word"


def test_duplicate_kana_variant_and_homophone(client):
    make(client, "会う", hiragana="あう", pos="verb", meanings=[{"meaning": "만나다"}])
    # 가나 표기 + 같은 뜻 → 같은 단어일 가능성
    r = client.post("/api/words/check-duplicates", json={"surface": "あう", "pos": "verb", "meanings": ["만나다"]})
    assert r.json()["matches"][0]["match_type"] == "kana_variant"
    # 다른 한자(合う) → 동음이의어, 저장은 막지 않음
    r = client.post("/api/words/check-duplicates", json={"surface": "合う", "hiragana": "あう", "pos": "verb", "meanings": ["맞다"]})
    assert r.json()["matches"][0]["match_type"] == "homophone"
    assert r.json()["is_duplicate"] is False
    make(client, "合う", hiragana="あう", pos="verb", meanings=[{"meaning": "맞다"}])


def test_same_form_different_pos_saved_separately(client):
    make(client, "明日", hiragana="あした", pos="noun", meanings=[{"meaning": "내일"}])
    r = client.post("/api/words/check-duplicates", json={"surface": "明日", "hiragana": "あした", "pos": "adverb"})
    assert r.json()["matches"][0]["match_type"] == "same_form_diff_pos"
    make(client, "明日", hiragana="あした", pos="adverb")  # 품사가 다르면 저장 가능


def test_diff_reading_detected(client):
    make(client, "今日", hiragana="きょう", pos="noun", meanings=[{"meaning": "오늘"}])
    r = client.post("/api/words/check-duplicates", json={"surface": "今日", "hiragana": "こんにち", "pos": "noun", "meanings": ["요즘"]})
    assert r.json()["matches"][0]["match_type"] == "diff_reading"


def test_force_separate_creates_new_sense(client):
    a = make(client, "かける", pos="verb", meanings=[{"meaning": "걸다"}])
    b = make(client, "かける", pos="verb", meanings=[{"meaning": "뿌리다"}], force_separate=True)
    assert a["id"] != b["id"]
    assert client.get(f"/api/words/{b['id']}").json()["sense_group"] == 1


def test_search_filters_and_sort(client):
    make(client, "水", hiragana="みず", pos="noun", jlpt_level="N5", meanings=[{"meaning": "물"}], tags=["기초"], favorite=True)
    make(client, "走る", hiragana="はしる", pos="verb", jlpt_level="N5", meanings=[{"meaning": "달리다"}])
    make(client, "経済", hiragana="けいざい", pos="noun", jlpt_level="N3", meanings=[{"meaning": "경제"}])
    q = lambda **p: client.get("/api/words", params=p).json()  # noqa: E731
    assert q(q="水")["total"] == 1
    assert q(q="ハシル")["items"][0]["surface"] == "走る"  # 가타카나로 읽기 검색
    assert q(q="경제", search_in="meaning")["items"][0]["surface"] == "経済"
    assert q(jlpt="N5")["total"] == 2
    assert q(pos="verb")["total"] == 1
    assert q(favorite="true")["total"] == 1
    tags = client.get("/api/tags").json()
    assert q(tag_id=tags[0]["id"])["total"] == 1
    assert [w["hiragana"] for w in q(sort="gojuon")["items"]] == ["けいざい", "はしる", "みず"]
    assert q(status="unlearned")["total"] == 3
    page = q(page_size=2, page=2)
    assert page["total"] == 3 and len(page["items"]) == 1
    # SQL 인젝션 시도는 일반 문자열로 취급
    assert q(q="'; DROP TABLE words; --")["total"] == 0
    assert q()["total"] == 3


def test_bulk_actions(client):
    ids = [make(client, s)["id"] for s in ("一", "二", "三")]
    assert client.post("/api/words/bulk", json={"word_ids": ids, "action": "add_tags", "tags": ["숫자"]}).json()["affected"] == 3
    assert client.post("/api/words/bulk", json={"word_ids": ids[:1], "action": "set_favorite"}).json()["affected"] == 1
    wb = client.post("/api/wordbooks", json={"name": "숫자 단어장"}).json()
    client.post("/api/words/bulk", json={"word_ids": ids, "action": "add_to_wordbook", "wordbook_id": wb["id"]})
    assert client.get("/api/words", params={"wordbook_id": wb["id"]}).json()["total"] == 3
    assert client.post("/api/words/bulk", json={"word_ids": ids[:2], "action": "delete"}).json()["affected"] == 2
    assert client.get("/api/words").json()["total"] == 1
    assert client.get("/api/wordbooks").json()[0]["word_count"] == 1


def test_wordbook_and_tag_crud(client):
    wb = client.post("/api/wordbooks", json={"name": "JLPT"}).json()
    assert client.post("/api/wordbooks", json={"name": "JLPT"}).status_code == 409
    assert client.patch(f"/api/wordbooks/{wb['id']}", json={"name": "JLPT N3"}).json()["name"] == "JLPT N3"
    w = make(client, "猫", wordbook_ids=[wb["id"]])
    assert client.delete(f"/api/wordbooks/{wb['id']}").status_code == 204
    assert client.get(f"/api/words/{w['id']}").status_code == 200  # 단어는 남음
    t = client.post("/api/tags", json={"name": "동물"}).json()
    assert client.post("/api/tags", json={"name": "동물"}).status_code == 409
    assert client.delete(f"/api/tags/{t['id']}").status_code == 204


def test_settings(client):
    s = client.get("/api/settings").json()
    assert s["store_scan_images"] is False and s["goal_new_words"] == 10
    s = client.put("/api/settings", json={"goal_new_words": 15, "theme": "dark"}).json()
    assert s["goal_new_words"] == 15 and s["theme"] == "dark"
    assert client.put("/api/settings", json={"goal_new_words": -1}).status_code == 422
    assert client.put("/api/settings", json={"unknown": 1}).status_code == 422


def test_health_without_ai_key(client):
    assert client.get("/api/health").json()["ai_enabled"] is False


def test_added_words_counted_in_daily_learning(client, db):
    from app.models import DailyLearning
    make(client, "空")
    make(client, "海")
    assert db.query(DailyLearning).one().added_words == 2


def test_merge_actions_protect_user_edits(client):
    w = make(client, "行く", hiragana="いく", pos="verb", meanings=[{"meaning": "가다"}])
    # 사용자가 JLPT 수준을 직접 수정
    client.patch(f"/api/words/{w['id']}", json={"jlpt_level": "N5"})
    new = {"surface": "行く", "hiragana": "いく", "pos": "verb", "jlpt_level": "N4", "verb_group": "godan",
           "meanings": [{"meaning": "가다"}, {"meaning": "진행되다", "origin": "ai"}],
           "field_origins": {"verb_group": "ai", "jlpt_level": "ai"}}
    r = client.post(f"/api/words/{w['id']}/merge", json={"action": "add_meaning", "word": new}).json()
    assert r["added_meanings"] == 1 and r["word"]["meanings"] == ["가다", "진행되다"]
    r = client.post(f"/api/words/{w['id']}/merge", json={"action": "update_existing", "word": new}).json()
    assert r["updated_fields"] == ["verb_group"] and r["skipped_user_fields"] == ["jlpt_level"]
    assert r["word"]["jlpt_level"] == "N5" and r["word"]["field_origins"]["verb_group"] == "ai"
    # 명시적 동의가 있을 때만 사용자 수정값을 덮어씀
    r = client.post(f"/api/words/{w['id']}/merge", json={"action": "update_existing", "word": new, "overwrite_user_edits": True}).json()
    assert r["word"]["jlpt_level"] == "N4"
    r = client.post(f"/api/words/{w['id']}/merge", json={"action": "keep_existing", "word": new}).json()
    assert r["added_meanings"] == 0
