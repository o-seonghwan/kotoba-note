"""3단계: 노래 검색·가사 입력·가사 어휘 분석·저장 테스트. 외부 API(iTunes, Gemini)는 가짜로 대체한다."""
from __future__ import annotations

import httpx
import pytest

from app.ai import errors
from app.ai import service as ai
from app.lyrics import lyrics_input as li
from app.lyrics import song_search
from app.models import AICache, Song, SongWord, Word
from app.services import songs as svc
from tests.fakes import FakeProvider, make_image

LYRICS = "君に会いたくて 待っていたよ\n夜空に輝く星を見上げた\nああ 東京の街で泣いてしまった\n君に会いたくて\n美しくない夢を見た"


@pytest.fixture()
def fake_ai(monkeypatch):
    holder = {}

    def install(responses):
        p = FakeProvider(responses)
        ai.set_provider_override(p)
        ai.rate_limiter.reset()
        monkeypatch.setattr(ai, "ai_available", lambda: True)
        monkeypatch.setattr(svc.ai, "ai_available", lambda: True)
        holder["p"] = p
        return p

    yield install
    ai.set_provider_override(None)


def _song(client, **kw):
    body = {"title": "テスト曲", "artist": "テスト歌手", **kw}
    r = client.post("/api/songs", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ───── 노래 검색 ─────

class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text


def test_search_parses_and_dedupes():
    import json
    payload = {"results": [
        {"kind": "song", "trackId": 1, "trackName": "曲A", "artistName": "歌手", "collectionName": "アルバム",
         "releaseDate": "2020-01-02T08:00:00Z", "artworkUrl100": "https://x/100x100bb.jpg", "trackViewUrl": "https://music.apple.com/1"},
        {"kind": "song", "trackId": 1, "trackName": "曲A"},
        {"kind": "music-video", "trackId": 2, "trackName": "MV"},
    ]}
    calls = {}

    def get(url, params, timeout):
        calls.update(params)
        return _Resp(200, json.dumps(payload))

    res = song_search.search_songs("曲A", http_get=get)
    assert len(res) == 1 and res[0].external_id == "itunes:1"
    assert res[0].release_date == "2020-01-02" and "300x300bb" in res[0].artwork_url
    assert calls["country"] == "JP" and calls["entity"] == "song"


def test_search_errors_are_korean():
    def timeout(*a, **k):
        raise httpx.ConnectTimeout("t")

    with pytest.raises(song_search.SongSearchError, match="시간이 초과"):
        song_search.search_songs("x", http_get=timeout)
    with pytest.raises(song_search.SongSearchError, match="너무 많습니다"):
        song_search.search_songs("x", http_get=lambda *a, **k: _Resp(429, ""))
    assert song_search.search_songs("   ") == []


def test_search_endpoint_503(client, monkeypatch):
    def boom(q, limit=20):
        raise song_search.SongSearchError()
    monkeypatch.setattr("app.routers.songs.search_songs", boom)
    r = client.get("/api/songs/search", params={"q": "abc"})
    assert r.status_code == 503 and "직접 입력" in r.json()["detail"]


# ───── 가사 입력 ─────

def test_clean_lyrics_rules():
    assert li.clean_lyrics("  君に\r\n\r\n\r\n会いたい  \n") == "君に\n\n会いたい"
    with pytest.raises(li.LyricsError):
        li.clean_lyrics("   ")
    with pytest.raises(li.LyricsError, match="일본어"):
        li.clean_lyrics("hello world")
    with pytest.raises(li.LyricsError, match="너무 깁니다"):
        li.clean_lyrics("あ" * (li.MAX_LYRICS_CHARS + 1))


@pytest.mark.parametrize("enc", ["utf-8", "utf-8-sig", "cp932", "euc_jp", "utf-16"])
def test_decode_txt_encodings(enc):
    assert li.decode_txt("夜空に輝く星".encode(enc)) == "夜空に輝く星"


def test_txt_endpoint(client):
    r = client.post("/api/lyrics/from-txt", files={"file": ("a.txt", "星を見上げた\n".encode("cp932"), "text/plain")})
    assert r.status_code == 200 and r.json()["text"] == "星を見上げた"
    r = client.post("/api/lyrics/from-txt", files={"file": ("a.txt", b"", "text/plain")})
    assert r.status_code == 422


def test_image_ocr_requires_ai(client):
    r = client.post("/api/lyrics/from-image", files={"file": ("a.png", make_image(), "image/png")})
    assert r.status_code == 503


def test_image_ocr_not_cached(client, engine, fake_ai):
    p = fake_ai([{"has_japanese_text": True, "lines": ["夜空に輝く星", "見上げた"]}])
    r = client.post("/api/lyrics/from-image", files={"file": ("a.png", make_image(), "image/png")})
    assert r.status_code == 200 and r.json()["text"] == "夜空に輝く星\n見上げた"
    assert "데이터" in p.calls[0]["system"] or "지시" in p.calls[0]["system"]
    from sqlalchemy.orm import Session
    with Session(engine) as s:
        assert s.query(AICache).count() == 0  # 가사 OCR 결과는 캐시에 남기지 않음


# ───── 형태소 기반 추출 ─────

def test_extract_groups_usage_forms():
    entries, total = svc.extract_entries(LYRICS, svc.AnalyzeOptions())
    by = {e.lemma: e for e in entries}
    assert by["会う"].occurrences == 2 and by["会う"].surface_forms == ["会いたくて"]
    assert by["待つ"].surface_forms == ["待っていた"] and by["待つ"].verb_group == "godan"
    assert by["泣く"].surface_forms == ["泣いてしまった"]
    assert by["美しい"].surface_forms == ["美しくない"]
    assert by["見上げる"].verb_group == "ichidan" and by["見上げる"].hiragana == "みあげる"
    assert "いる" not in by and "しまう" not in by  # 보조동사는 따로 세지 않음
    assert "に" not in by and "ああ" not in by  # 기본값: 조사·감탄사 제외
    assert "東京" in by  # 기본값: 고유명사 포함
    assert total == sum(e.occurrences for e in entries)


def test_extract_toggles():
    entries, _ = svc.extract_entries(LYRICS, svc.AnalyzeOptions(include_particles=True, include_auxiliaries=True,
                                                               include_interjections=True, include_proper_nouns=False))
    by = {e.lemma: e for e in entries}
    assert by["に"].pos == "particle" and by["ああ"].pos == "interjection" and by["たい"].pos == "auxiliary"
    assert "東京" not in by


def test_importance_rule():
    assert svc.importance(1, "noun") == 1
    assert svc.importance(2, "verb") == 2
    assert svc.importance(5, "verb") == 3
    assert svc.importance(5, "particle") == 2


# ───── 분석 API ─────

def test_analyze_without_ai_and_status(client):
    # 기존 단어: 星(암기 완료로 표시), 夢(미학습)
    r = client.post("/api/words", json={"surface": "星", "hiragana": "ほし", "pos": "noun", "meanings": [{"meaning": "별"}]})
    star_id = r.json()["id"]
    client.post("/api/words", json={"surface": "夢", "hiragana": "ゆめ", "pos": "noun"})
    from app.database import get_db
    from app.main import app as fastapi_app
    gen = fastapi_app.dependency_overrides[get_db]()
    s = next(gen)
    s.get(Word, star_id).status = "mastered"
    s.commit()
    s.close()

    song = _song(client)
    r = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS})
    assert r.status_code == 200, r.text
    data = r.json()
    items = {i["lemma"]: i for i in data["items"]}
    assert items["星"]["status"] == "mastered" and items["星"]["word_id"] == star_id
    assert items["星"]["existing_meanings"] == ["별"]
    assert items["夢"]["status"] == "registered"
    assert items["会う"]["status"] == "new" and items["会う"]["meanings"] == []
    st = data["stats"]
    assert st["unique_words"] == len(data["items"]) and st["registered"] == 2 and st["mastered"] == 1
    assert st["top_words"][0]["occurrences"] == 2
    assert st["jlpt_distribution"]["unknown"] == len(data["items"])  # AI 없이 JLPT 수치를 만들지 않음
    assert data["ai"]["used"] is False


def test_analyze_validation(client):
    song = _song(client)
    assert client.post(f"/api/songs/{song['id']}/analyze", json={"text": "only english"}).status_code == 422
    assert client.post("/api/songs/999/analyze", json={"text": LYRICS}).status_code == 404


def test_analyze_ai_requested_but_off(client):
    song = _song(client)
    r = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS, "use_ai": True})
    assert r.status_code == 200 and "꺼져" in r.json()["ai"]["error"]


def test_analyze_with_ai_enrichment_and_cache(client, fake_ai):
    song = _song(client)
    entries, _ = svc.extract_entries(LYRICS, svc.AnalyzeOptions())
    words = [{"id": i, "meanings_ko": [f"뜻{i}"], "context_meaning_ko": f"문맥{i}", "jlpt_estimate": "N4"}
             for i in range(len(entries))] + [{"id": 999, "meanings_ko": ["없는 id"]}]
    p = fake_ai([{"words": words}])
    r = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS, "use_ai": True})
    data = r.json()
    assert data["ai"]["used"] and data["ai"]["calls"] == 1
    first = data["items"][0]
    assert first["meanings"] == [{"meaning": "뜻0", "origin": "ai"}] and first["context_meaning"] == "문맥0"
    assert first["jlpt_level"] == "N4" and first["jlpt_origin"] == "ai"
    assert data["stats"]["jlpt_distribution"]["N4"] == len(entries)
    # 프롬프트에 데이터 경계 문구 + 가사 생성 금지
    assert "가사를 새로 쓰거나" in p.calls[0]["system"]
    # 같은 가사 재분석 → 캐시 사용 (추가 호출 없음)
    r2 = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS, "use_ai": True})
    assert r2.json()["ai"]["cached"] is True and len(p.calls) == 1


def test_analyze_ai_failure_falls_back(client, fake_ai):
    fake_ai([errors.AIAuthError()])
    song = _song(client)
    r = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS, "use_ai": True})
    assert r.status_code == 200
    assert r.json()["ai"]["used"] is False and "API Key" in r.json()["ai"]["error"]
    assert len(r.json()["items"]) > 0


# ───── 저장 ─────

def _save_items(items, actions=None):
    out = []
    for it in items:
        act = (actions or {}).get(it["lemma"]) or ("link" if it["word_id"] else "new")
        out.append({k: it[k] for k in ("key", "word_id", "lemma", "kanji", "hiragana", "pos", "verb_group",
                                        "adjective_type", "jlpt_level", "jlpt_origin", "context_meaning",
                                        "occurrences", "surface_forms", "importance")}
                   | {"action": act, "meanings": it["meanings"] or [{"meaning": "직접 뜻", "origin": "user"}]})
    return out


def test_save_creates_links_and_song_wordbook(client, engine):
    existing = client.post("/api/words", json={"surface": "星", "hiragana": "ほし", "pos": "noun",
                                               "meanings": [{"meaning": "별(내가 쓴 뜻)"}]}).json()
    song = _song(client, external_id="itunes:42")
    data = client.post(f"/api/songs/{song['id']}/analyze", json={"text": LYRICS}).json()
    items = _save_items(data["items"], {"夢": "skip"})
    r = client.post(f"/api/songs/{song['id']}/save", json={"items": items, "summary": data["stats"], "lyrics_source": "paste"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["summary"]["linked"] == 1 and res["summary"]["skipped"] == 1
    assert res["summary"]["created"] == len(items) - 2

    detail = client.get(f"/api/songs/{song['id']}").json()
    assert detail["wordbook_id"] == res["wordbook_id"] and detail["word_count"] == len(items) - 1
    au = next(w for w in detail["words"] if w["lemma"] == "会う")
    assert au["occurrences"] == 2 and au["surface_forms"] == ["会いたくて"]
    assert detail["analysis_summary"]["unique_words"] == len(items)
    assert detail["lyrics_source"] == "paste"

    # 기존 단어의 사용자 뜻은 그대로, 노래 출처만 추가
    star = client.get(f"/api/words/{existing['id']}").json()
    assert star["meanings"] == ["별(내가 쓴 뜻)"]
    assert any(s["kind"] == "song" for s in star["sources"])

    # 가사 원문은 어디에도 저장되지 않음
    from sqlalchemy.orm import Session
    with Session(engine) as s:
        song_row = s.get(Song, song["id"])
        assert "君に会いたくて 待っていたよ" not in str(song_row.analysis_summary)
        assert all("待っていたよ" not in (sw.context_meaning or "") for sw in s.query(SongWord))

    # 단어 상세: 사용 형태(출처 문맥)
    au_word = client.get(f"/api/words/{au['id']}").json()
    assert "会いたくて" in au_word["source_contexts"].values()


def test_same_word_in_two_songs_is_one_row(client, engine):
    s1, s2 = _song(client, title="曲1"), _song(client, title="曲2")
    for s in (s1, s2):
        data = client.post(f"/api/songs/{s['id']}/analyze", json={"text": "夜空に輝く星"}).json()
        r = client.post(f"/api/songs/{s['id']}/save", json={"items": _save_items(data["items"])})
        assert r.status_code == 200
    from sqlalchemy.orm import Session
    with Session(engine) as s:
        assert s.query(Word).filter(Word.lemma == "星").count() == 1
        star = s.query(Word).filter(Word.lemma == "星").one()
        assert s.query(SongWord).filter(SongWord.word_id == star.id).count() == 2
    # 두 번째 노래 분석 시에는 이미 등록된 단어로 표시
    data = client.post(f"/api/songs/{s2['id']}/analyze", json={"text": "夜空に輝く星"}).json()
    assert all(i["status"] == "registered" for i in data["items"])


def test_save_new_when_word_appeared_meanwhile_links(client):
    song = _song(client)
    data = client.post(f"/api/songs/{song['id']}/analyze", json={"text": "星"}).json()
    client.post("/api/words", json={"surface": "星", "hiragana": "ほし", "pos": "noun"})
    r = client.post(f"/api/songs/{song['id']}/save", json={"items": _save_items(data["items"])})
    assert r.json()["summary"] == {"created": 0, "linked": 1, "skipped": 0, "error": 0}


def test_song_create_dedupe_list_delete_keeps_words(client):
    a = _song(client, external_id="itunes:7", artwork_url="javascript:alert(1)")
    assert a["artwork_url"] is None  # https 가 아닌 URL은 저장하지 않음
    b = _song(client, external_id="itunes:7")
    assert b["already_exists"] and b["id"] == a["id"]
    data = client.post(f"/api/songs/{a['id']}/analyze", json={"text": "星"}).json()
    client.post(f"/api/songs/{a['id']}/save", json={"items": _save_items(data["items"])})
    lst = client.get("/api/songs").json()
    assert lst[0]["word_count"] == 1 and lst[0]["completion"] == 0.0
    assert client.delete(f"/api/songs/{a['id']}").status_code == 200
    assert client.get(f"/api/songs/{a['id']}").status_code == 404
    words = client.get("/api/words").json()
    assert words["total"] == 1  # 단어는 남는다
    assert all(b["kind"] != "song" for b in client.get("/api/wordbooks").json())
