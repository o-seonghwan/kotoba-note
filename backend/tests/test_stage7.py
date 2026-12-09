"""7단계 최종 검수 — 교차 출처 요청 차단(CSRF), 오류 응답 형식, AI 없이 동작, 업로드 제한."""
import pytest

from app.main import ALLOWED_ORIGINS
from app.services import backup, transfer

EVIL = "https://evil.example.com"


@pytest.fixture(autouse=True)
def tmp_backups(tmp_path, monkeypatch):
    d = tmp_path / "backups"
    d.mkdir()
    monkeypatch.setattr(backup, "backup_dir", lambda: d)
    return d


# ───────────── 교차 출처 차단 ─────────────

def test_foreign_origin_cannot_change_data(client):
    r = client.post("/api/words", json={"surface": "猫", "hiragana": "ねこ"}, headers={"Origin": EVIL})
    assert r.status_code == 403
    assert "허용되지 않은 출처" in r.json()["detail"]
    assert client.get("/api/words").json()["total"] == 0


def test_foreign_origin_blocked_for_multipart_and_reset(client):
    csv = "일본어,히라가나,뜻\n猫,ねこ,고양이\n".encode("utf-8-sig")
    r = client.post("/api/import/commit", files={"file": ("a.csv", csv, "text/csv")}, headers={"Origin": EVIL})
    assert r.status_code == 403
    r = client.post("/api/reset/learning", json={"confirm": "학습 기록 초기화"}, headers={"Origin": EVIL})
    assert r.status_code == 403
    r = client.post("/api/backups/upload", files={"file": ("x.db", b"x", "application/octet-stream")},
                    data={"restore_now": "true", "confirm": "복구"}, headers={"Origin": EVIL})
    assert r.status_code == 403
    assert client.get("/api/words").json()["total"] == 0


def test_allowed_origins_and_no_origin_work(client):
    for origin, (sf, hi) in zip(ALLOWED_ORIGINS, [("猫", "ねこ"), ("鳥", "とり"), ("魚", "さかな")]):
        r = client.post("/api/words", json={"surface": sf, "hiragana": hi}, headers={"Origin": origin})
        assert r.status_code == 201, origin
    # 브라우저 밖 도구(Origin 없음)는 그대로 허용
    assert client.post("/api/words", json={"surface": "犬", "hiragana": "いぬ"}).status_code == 201
    # 읽기 요청은 출처와 무관하게 막지 않는다(CORS 가 응답 읽기를 막음)
    assert client.get("/api/words", headers={"Origin": EVIL}).status_code == 200


def test_cors_preflight_only_for_allowed_origin(client):
    ok = client.options("/api/words", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/words", headers={"Origin": EVIL, "Access-Control-Request-Method": "POST"})
    assert bad.headers.get("access-control-allow-origin") is None


# ───────────── 오류 응답 ─────────────

def test_errors_are_korean_json(client):
    r = client.get("/api/words/99999")
    assert r.status_code == 404 and isinstance(r.json()["detail"], str)
    r = client.post("/api/words", json={"surface": "", "hiragana": ""})
    assert r.status_code == 422 and r.json()["detail"].startswith("입력값을 확인해 주세요")
    r = client.get("/api/stats", params={"days": -1})
    assert r.status_code == 422


def test_ai_features_return_503_without_key(client):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    r = client.post("/api/scan/analyze", files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]
    assert client.post("/api/lyrics/from-image", files={"file": ("a.png", png, "image/png")}).status_code == 503
    assert client.post("/api/reading", json={}).status_code == 503
    assert client.get("/api/health").json()["ai_enabled"] is False


def test_core_features_work_without_ai(client):
    wid = client.post("/api/words", json={"surface": "食べる", "hiragana": "たべる", "pos": "verb",
                                           "meanings": [{"meaning": "먹다"}]}).json()["id"]
    assert client.post("/api/study/review", json={"word_id": wid, "rating": 3, "elapsed_ms": 5000}).status_code == 200
    assert client.get("/api/dashboard").status_code == 200
    assert client.get("/api/stats").status_code == 200
    assert client.get(f"/api/conjugation/{wid}").status_code == 200
    r = client.get("/api/export/words", params={"format": "csv"})
    assert r.status_code == 200 and "食べる" in r.content.decode("utf-8-sig")


def test_import_rejects_oversized_file(client, monkeypatch):
    monkeypatch.setattr(transfer, "MAX_FILE_BYTES", 100)
    r = client.post("/api/import/preview", files={"file": ("big.csv", b"a" * 500, "text/csv")})
    assert r.status_code == 413 and "너무 큽니다" in r.json()["detail"]


def test_backup_name_traversal_rejected(client):
    for name in ["..%2Fkotoba.db", "kotoba.db", "manual-x.db"]:
        r = client.get(f"/api/backups/{name}")
        assert r.status_code in (400, 404), name


# ───────────── GitHub Pages 화면 ─────────────

PAGES = "https://o-seonghwan.github.io"


def test_pages_origin_allowed(client):
    assert PAGES in ALLOWED_ORIGINS
    r = client.post("/api/words", json={"surface": "空", "hiragana": "そら"}, headers={"Origin": PAGES})
    assert r.status_code == 201
    assert r.headers.get("access-control-allow-origin") == PAGES
    # 같은 github.io 의 다른 사용자 주소는 허용하지 않는다
    r = client.post("/api/words", json={"surface": "海", "hiragana": "うみ"}, headers={"Origin": "https://someone-else.github.io"})
    assert r.status_code == 403


def test_private_network_preflight_only_for_allowed(client):
    h = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Private-Network": "true"}
    ok = client.options("/api/words", headers={"Origin": PAGES, "Access-Control-Request-Headers": "content-type", **h})
    assert ok.status_code == 200
    assert ok.headers.get("access-control-allow-private-network") == "true"
    bad = client.options("/api/words", headers={"Origin": EVIL, **h})
    assert bad.status_code == 400
    assert bad.headers.get("access-control-allow-origin") is None
