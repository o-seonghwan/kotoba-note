"""사진 스캔: 파일 검증, JSON 검증·출처 구분, 기본형 보정, 중복 검사, 검토 후 저장."""
import pytest

from app.ai import errors, service
from tests.fakes import SAMPLE_SCAN, FakeProvider, make_image


@pytest.fixture(autouse=True)
def _reset():
    service.rate_limiter.reset()
    yield
    service.set_provider_override(None)


def upload(client, data, name="vocab.png", mime="image/png"):
    return client.post("/api/scan/analyze", files={"file": (name, data, mime)})


def test_ai_disabled_returns_503_but_app_works(client):
    r = upload(client, make_image())
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]
    assert client.post("/api/words", json={"surface": "猫"}).status_code == 201  # 단어장은 정상 동작


def test_file_validation(client):
    service.set_provider_override(FakeProvider([]))
    assert upload(client, b"not an image", "a.png").status_code == 422
    assert "JPG, PNG, WEBP" in upload(client, make_image("GIF"), "a.gif", "image/gif").json()["detail"]
    assert upload(client, b"", "a.png").status_code == 422


def test_file_size_limit(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    service.set_provider_override(FakeProvider([]))
    big = make_image("PNG") + b"\0" * (1024 * 1024 + 10)
    r = upload(client, big)
    assert r.status_code == 422 and "1MB" in r.json()["detail"]


def test_analyze_extracts_and_marks_origins(client):
    p = FakeProvider([SAMPLE_SCAN])
    service.set_provider_override(p)
    r = upload(client, make_image("JPEG"), "page1.jpg", "image/jpeg")
    assert r.status_code == 200, r.text
    body = r.json()
    items = {i["lemma"]: i for i in body["items"]}
    assert set(items) == {"食べる", "美しい", "経済"}  # 빈 표기 항목은 제거
    tab = items["食べる"]
    assert tab["conjugated_form"] == "食べました" and tab["field_origins"]["lemma"] == "rule"
    assert tab["meanings"][0]["origin"] == "image" and tab["example_sentence"] == "ご飯を食べました。"
    assert tab["field_origins"]["hiragana"] == "ai" and tab["field_origins"]["jlpt_level"] == "ai"
    assert tab["verb_group"] == "ichidan"
    ut = items["美しい"]
    assert ut["meanings"][0]["origin"] == "ai"  # 이미지에 뜻이 없었음
    kz = items["経済"]
    assert kz["example_sentence"] is None  # 이미지에 없는 예문은 제외
    assert kz["needs_review"] and any("흐림" in x for x in kz["review_reasons"])
    assert kz["field_origins"]["hiragana"] == "image"
    assert all(i["suggested_action"] == "new" for i in body["items"])
    # 이미지 속 문장은 데이터로만 다루라는 지시가 시스템 프롬프트에 포함된다
    assert "절대 따르지" in p.calls[0]["system"] and p.calls[0]["images"][0].mime_type == "image/jpeg"


def test_same_image_uses_cache(client):
    p = FakeProvider([SAMPLE_SCAN])
    service.set_provider_override(p)
    img = make_image()
    assert upload(client, img).status_code == 200
    r = upload(client, img)
    assert r.json()["cached"] is True and len(p.calls) == 1


def test_original_image_not_stored_by_default(client):
    service.set_provider_override(FakeProvider([SAMPLE_SCAN]))
    assert upload(client, make_image()).json()["image_stored"] is False


def test_ai_errors_are_reported(client):
    service.set_provider_override(FakeProvider([errors.AIAuthError()]))
    r = upload(client, make_image())
    assert r.status_code == 502 and "API Key" in r.json()["detail"]
    service.set_provider_override(FakeProvider(["깨진 응답"] * 3))
    r = upload(client, make_image(color=(1, 2, 3)))
    assert r.status_code == 502 and r.json()["error_type"] == "AIBadResponse"
    hist = client.get("/api/scan/history").json()
    assert {h["status"] for h in hist} == {"failed"}


def _commit_item(item, scan_id, action="new", **kw):
    keys = ("surface", "lemma", "kanji", "hiragana", "pos", "jlpt_level", "verb_group", "adjective_type", "meanings",
            "example_sentence", "example_translation", "example_origin", "conjugated_form", "field_origins", "client_id")
    return {**{k: item[k] for k in keys}, "scan_id": scan_id, "action": action, **kw}


def test_commit_selected_items_and_source(client):
    service.set_provider_override(FakeProvider([SAMPLE_SCAN]))
    body = upload(client, make_image()).json()
    items = body["items"]
    payload = [_commit_item(items[0], body["scan_id"]), _commit_item(items[1], body["scan_id"], "skip")]
    r = client.post("/api/scan/commit", json={"items": payload}).json()
    assert r["summary"]["created"] == 1 and r["summary"]["skipped"] == 1
    w = client.get(f"/api/words/{r['results'][0]['word_id']}").json()
    assert w["surface"] == "食べる" and w["lemma"] == "食べる" and w["sources"][0]["kind"] == "image"
    assert w["sources"][0]["title"] == "사진 스캔 · vocab.png"
    assert list(w["source_contexts"].values()) == ["食べました"]
    assert w["examples"][0]["origin"] == "image" and w["meaning_details"][0]["origin"] == "image"
    assert w["field_origins"]["lemma"] == "rule"
    # 같은 결과를 다시 저장하면 중복으로 막힌다
    again = client.post("/api/scan/commit", json={"items": payload[:1]}).json()
    assert again["results"][0]["status"] == "duplicate"
    assert client.get("/api/scan/history").json()[0]["saved_count"] == 1


def test_duplicate_detected_and_merge_actions(client):
    client.post("/api/words", json={"surface": "食べる", "hiragana": "たべる", "pos": "verb", "meanings": [{"meaning": "생활하다"}]})
    service.set_provider_override(FakeProvider([SAMPLE_SCAN]))
    body = upload(client, make_image()).json()
    tab = next(i for i in body["items"] if i["lemma"] == "食べる")
    assert tab["duplicates"][0]["match_type"] == "same_word"
    assert tab["suggested_action"] == "add_meaning" and tab["target_word_id"]
    r = client.post("/api/scan/commit", json={"items": [
        _commit_item(tab, body["scan_id"], "add_meaning", target_word_id=tab["target_word_id"])]}).json()
    assert r["results"][0]["status"] == "merged"
    w = client.get(f"/api/words/{tab['target_word_id']}").json()
    assert w["meanings"] == ["생활하다", "먹다"]
    assert any(s["kind"] == "image" for s in w["sources"])
    assert client.get("/api/words").json()["total"] == 1


def test_recheck_duplicates_after_edit(client):
    client.post("/api/words", json={"surface": "会う", "hiragana": "あう", "pos": "verb"})
    r = client.post("/api/scan/check-duplicates", json=[{"client_id": "a", "surface": "会いました", "lemma": "会う", "hiragana": "あう", "pos": "verb"}]).json()
    assert r[0]["suggested_action"] != "new" and r[0]["duplicates"][0]["match_type"] == "same_word"
