"""클라우드 배포 — 1인용 로그인, 같은 주소 허용, 화면 파일 제공, 백업 폴더 지정."""
import pytest
from pydantic import SecretStr

from app import auth
from app.config import get_settings

PW = "correct-horse-9"


@pytest.fixture()
def login_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_password_hash", SecretStr(auth.hash_password(PW)))
    monkeypatch.setattr(s, "session_secret", SecretStr("x" * 64))
    auth.reset_all()
    yield
    auth.reset_all()


def test_hash_and_verify():
    h = auth.hash_password(PW)
    assert h.startswith("scrypt:") and "$" not in h and PW not in h
    assert auth.verify_password(PW, h)
    assert not auth.verify_password("wrong-password", h)
    assert not auth.verify_password(PW, "garbage")
    with pytest.raises(auth.AuthError):
        auth.hash_password("short")


def test_token_sign_and_expiry(monkeypatch):
    monkeypatch.setattr(get_settings(), "session_secret", SecretStr("s" * 64))
    t = auth.make_token(7, 3, now=1000)
    assert auth.parse_token(t, now=1001) == (7, 3)
    assert auth.parse_token(t, now=1000 + 31 * 86400) is None  # 기본 30일 후 만료
    v, uid, sv, exp, nonce, sig = t.split(".")
    assert auth.parse_token(f"{v}.{uid}.{sv}.{int(exp) + 999999}.{nonce}.{sig}", now=1001) is None  # 만료일 조작
    assert auth.parse_token(f"{v}.1.{sv}.{exp}.{nonce}.{sig}", now=1001) is None  # 다른 사용자로 조작
    assert auth.parse_token("abc", now=1001) is None


def test_no_login_mode_by_default(client):
    st = client.get("/api/auth/status").json()
    assert st["auth_mode"] == "none" and st["authenticated"] is True and st["user"]["is_admin"] is True
    assert client.get("/api/words").status_code == 200


def test_login_required_when_hash_set(client, login_on):
    st = client.get("/api/auth/status").json()
    assert st["auth_mode"] == "password" and st["authenticated"] is False and st["user"] is None
    r = client.get("/api/words")
    assert r.status_code == 401 and r.json()["detail"] == "로그인이 필요합니다."
    assert client.post("/api/words", json={"surface": "猫", "hiragana": "ねこ"}).status_code == 401
    assert client.get("/api/health").status_code == 200  # 상태 확인은 공개

    assert client.post("/api/auth/login", json={"password": "nope-nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": PW})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/words").status_code == 200
    assert client.get("/api/auth/status").json()["authenticated"] is True

    client.post("/api/auth/logout")
    assert client.get("/api/words").status_code == 401


def test_login_lockout_after_repeated_failures(client, login_on):
    for _ in range(auth.MAX_FAILS):
        assert client.post("/api/auth/login", json={"password": "wrong-pass"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": PW})  # 맞는 비밀번호도 잠금 중에는 거절
    assert r.status_code == 429 and "잠시 잠겼" in r.json()["detail"]


def test_global_lockout_even_if_ip_changes():
    auth.reset_all()
    for i in range(auth.MAX_FAILS_TOTAL):
        auth.record_fail(f"10.0.0.{i}", now=100)
    assert auth.locked_for("10.9.9.9", now=101) > 0
    assert auth.locked_for("10.9.9.9", now=100 + auth.WINDOW_SEC + 1) == 0
    auth.reset_all()


def test_same_origin_allowed_behind_proxy(client):
    h = {"Origin": "https://kotoba.example.app", "X-Forwarded-Host": "kotoba.example.app", "X-Forwarded-Proto": "https"}
    assert client.post("/api/words", json={"surface": "犬", "hiragana": "いぬ"}, headers=h).status_code == 201
    h2 = {**h, "Origin": "https://evil.example.com"}
    assert client.post("/api/words", json={"surface": "鳥", "hiragana": "とり"}, headers=h2).status_code == 403


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


def test_backup_dir_setting(monkeypatch, tmp_path):
    from app.services import backup
    monkeypatch.setattr(get_settings(), "backup_dir", str(tmp_path / "vol" / "backups"))
    assert backup.backup_dir() == tmp_path / "vol" / "backups"
    assert (tmp_path / "vol" / "backups").is_dir()


def test_spa_serving(tmp_path, monkeypatch):
    """화면 파일 제공: 정적 파일, 화면 주소 → index.html, 경로 조작 차단, 없는 API 는 404."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import app.main as main

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>APP</html>", encoding="utf-8")
    (dist / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    s = get_settings()
    monkeypatch.setattr(s, "serve_frontend", True)
    monkeypatch.setattr(s, "static_dir", str(dist))
    test_app = FastAPI()
    monkeypatch.setattr(main, "app", test_app)
    main._mount_frontend()
    c = TestClient(test_app)
    assert c.get("/").text == "<html>APP</html>"
    assert c.get("/words/3").text == "<html>APP</html>"
    r = c.get("/assets/a.js")
    assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
    assert "SECRET" not in c.get("/../secret.txt").text
    assert "SECRET" not in c.get("/%2e%2e/secret.txt").text
    assert c.get("/api/nothing").status_code == 404
