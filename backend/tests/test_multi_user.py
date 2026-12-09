"""여러 사용자 — 구글 로그인·초대 코드 가입, 사용자 간 데이터 격리, 사용자별 Gemini Key, 관리자 권한, 탈퇴."""
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select, text

from app import accounts, auth
from app.config import get_settings
from app.models import User, Word
from app.tenancy import all_users

ADMIN_EMAIL = "owner@example.com"
ENC_KEY = "ab" * 32

pytestmark = pytest.mark.filterwarnings("ignore:Setting per-request cookies")


@pytest.fixture()
def google_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "test-client.apps.googleusercontent.com")
    monkeypatch.setattr(s, "admin_email", ADMIN_EMAIL)
    monkeypatch.setattr(s, "session_secret", SecretStr("y" * 64))
    monkeypatch.setattr(s, "data_encryption_key", SecretStr(ENC_KEY))
    monkeypatch.setattr(s, "gemini_api_key", SecretStr(""))

    def fake_verify(credential: str) -> accounts.GoogleIdentity:
        # 테스트용 가짜 토큰: "sub|email|name" (실제 구글 서버에 접속하지 않는다)
        if credential.startswith("bad"):
            raise accounts.AccountError("구글 로그인 정보를 확인하지 못했습니다.", "invalid_token", 401)
        sub, email, name = credential.split("|")
        return accounts.GoogleIdentity(sub=sub, email=email, name=name)

    monkeypatch.setattr(accounts, "verify_google", fake_verify)
    auth.reset_all()
    yield
    auth.reset_all()


def _login(client, sub, email, invite=None):
    r = client.post("/api/auth/google", json={"credential": f"{sub}|{email}|{sub}-name", "invite_code": invite})
    return r


def _cookie(r):
    return {auth.COOKIE: r.cookies.get(auth.COOKIE)}


def _make_invite(client, admin_cookies, **kw):
    r = client.post("/api/admin/invites", json=kw, cookies=admin_cookies)
    assert r.status_code == 201, r.text
    return r.json()["code"]


def _two_users(client):
    a = _login(client, "sub-admin", ADMIN_EMAIL)
    assert a.status_code == 200 and a.json()["user"]["is_admin"] is True and a.json()["user"]["id"] == 1
    admin = _cookie(a)
    code = _make_invite(client, admin, note="친구", max_uses=1)
    b = _login(client, "sub-friend", "friend@example.com", code)
    assert b.status_code == 200 and b.json()["user"]["is_admin"] is False
    client.cookies.clear()
    return admin, _cookie(b)


def test_signup_requires_valid_invite(client, google_on):
    r = _login(client, "sub-x", "x@example.com")
    assert r.status_code == 403 and r.json()["code"] == "invite_required"
    r = _login(client, "sub-x", "x@example.com", "AAAA-BBBB-CCCC")
    assert r.status_code == 403 and r.json()["code"] == "invite_invalid"
    admin = _cookie(_login(client, "sub-admin", ADMIN_EMAIL))
    code = _make_invite(client, admin, max_uses=1)
    client.cookies.clear()
    assert _login(client, "sub-x", "x@example.com", code.lower()).status_code == 200  # 대소문자 무관
    client.cookies.clear()
    r = _login(client, "sub-y", "y@example.com", code)  # 1회용 코드는 다시 못 씀
    assert r.status_code == 403 and r.json()["code"] == "invite_invalid"
    # 이미 가입한 사람은 코드 없이 로그인
    assert _login(client, "sub-x", "x@example.com").status_code == 200


def test_invite_code_stored_hashed_and_revocable(client, google_on, db):
    admin = _cookie(_login(client, "sub-admin", ADMIN_EMAIL))
    r = client.post("/api/admin/invites", json={"max_uses": 3}, cookies=admin).json()
    code = r["code"]
    listed = client.get("/api/admin/invites", cookies=admin).json()["items"]
    assert "code" not in listed[0] and listed[0]["hint"] == code[-4:]
    raw = db.execute(text("SELECT code_hash FROM invites")).scalar()
    assert code not in raw
    assert client.delete(f"/api/admin/invites/{r['id']}", cookies=admin).status_code == 204
    client.cookies.clear()
    assert _login(client, "sub-z", "z@example.com", code).json()["code"] == "invite_invalid"


def test_data_isolated_between_users(client, google_on):
    admin, friend = _two_users(client)
    w_admin = client.post("/api/words", json={"surface": "猫", "hiragana": "ねこ", "meanings": [{"meaning": "고양이"}]}, cookies=admin)
    assert w_admin.status_code == 201
    # 같은 단어도 사용자마다 따로 저장(중복 아님)
    w_friend = client.post("/api/words", json={"surface": "猫", "hiragana": "ねこ", "meanings": [{"meaning": "캣"}]}, cookies=friend)
    assert w_friend.status_code == 201
    aid, fid = w_admin.json()["id"], w_friend.json()["id"]

    assert [w["id"] for w in client.get("/api/words", cookies=admin).json()["items"]] == [aid]
    assert [w["id"] for w in client.get("/api/words", cookies=friend).json()["items"]] == [fid]
    # 다른 사람 단어는 보이지도, 고치지도, 지우지도 못한다
    assert client.get(f"/api/words/{aid}", cookies=friend).status_code == 404
    assert client.patch(f"/api/words/{aid}", json={"memo": "해킹"}, cookies=friend).status_code == 404
    assert client.delete(f"/api/words/{aid}", cookies=friend).status_code == 404
    assert client.get(f"/api/words/{aid}", cookies=admin).status_code == 200

    # 태그·단어장·설정도 사용자별(같은 이름 허용)
    for c in (admin, friend):
        assert client.post("/api/wordbooks", json={"name": "JLPT"}, cookies=c).status_code == 201
    client.put("/api/settings", json={"theme": "dark"}, cookies=friend)
    assert client.get("/api/settings", cookies=admin).json()["theme"] == "light"
    assert client.get("/api/settings", cookies=friend).json()["theme"] == "dark"

    # 통계·내보내기도 자기 것만
    assert client.get("/api/dashboard", cookies=friend).status_code == 200
    exported = client.get("/api/export/words?format=json", cookies=friend).text
    assert "캣" in exported and "고양이" not in exported

    # 내 데이터 초기화는 내 단어만 지운다
    r = client.post("/api/reset/words", json={"confirm": "단어장 초기화"}, cookies=friend)
    assert r.status_code == 200, r.text
    assert client.get("/api/words", cookies=friend).json()["items"] == []
    assert len(client.get("/api/words", cookies=admin).json()["items"]) == 1


def test_full_backup_is_admin_only(client, google_on):
    admin, friend = _two_users(client)
    assert client.get("/api/backups", cookies=friend).status_code == 403
    assert client.post("/api/backups", cookies=friend).status_code == 403
    assert client.get("/api/admin/users", cookies=friend).status_code == 403
    assert client.post("/api/admin/invites", json={}, cookies=friend).status_code == 403
    assert client.get("/api/backups", cookies=admin).status_code == 200
    users = client.get("/api/admin/users", cookies=admin).json()["items"]
    assert [u["is_admin"] for u in users] == [True, False]


def test_deactivated_user_is_logged_out(client, google_on):
    admin, friend = _two_users(client)
    uid = client.get("/api/account", cookies=friend).json()["id"]
    assert client.patch(f"/api/admin/users/{uid}", json={"is_active": False}, cookies=admin).status_code == 200
    assert client.get("/api/words", cookies=friend).status_code == 401
    client.cookies.clear()
    assert _login(client, "sub-friend", "friend@example.com").json()["code"] == "disabled"


def test_logout_all_invalidates_old_cookie(client, google_on):
    admin, friend = _two_users(client)
    assert client.post("/api/account/logout-all", cookies=friend).status_code == 200
    assert client.get("/api/words", cookies=friend).status_code == 401


def test_user_gemini_key_encrypted_and_scoped(client, google_on, db):
    admin, friend = _two_users(client)
    # 서버 Key 없음 + 본인 Key 없음 → AI 사용 불가
    assert client.get("/api/health", cookies=friend).json()["ai_enabled"] is False
    assert client.put("/api/account/gemini-key", json={"api_key": "short"}, cookies=friend).status_code == 400
    key = "AIzaSy" + "k" * 33
    me = client.put("/api/account/gemini-key", json={"api_key": key}, cookies=friend).json()
    assert me["has_gemini_key"] is True and me["gemini_key_hint"] == key[-4:] and key not in str(me)
    with all_users():
        stored = db.scalar(select(User.gemini_key_enc).where(User.id == me["id"]))
    assert stored and key not in stored
    assert accounts.decrypt_key(stored, me["id"]) == key
    assert accounts.decrypt_key(stored, 1) is None  # 다른 사용자 것으로는 풀리지 않음
    assert client.get("/api/health", cookies=friend).json()["ai_enabled"] is True
    assert client.get("/api/health", cookies=admin).json()["ai_enabled"] is False  # 관리자도 Key 없으면 불가
    assert client.delete("/api/account/gemini-key", cookies=friend).json()["has_gemini_key"] is False


def test_server_key_only_for_admin(client, google_on, monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("AIzaSy" + "s" * 33))
    admin, friend = _two_users(client)
    assert client.get("/api/health", cookies=admin).json()["ai_enabled"] is True
    assert client.get("/api/health", cookies=friend).json()["ai_enabled"] is False


def test_key_save_needs_encryption_key(client, google_on, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_encryption_key", None)
    admin, friend = _two_users(client)
    r = client.put("/api/account/gemini-key", json={"api_key": "AIzaSy" + "k" * 33}, cookies=friend)
    assert r.status_code == 503 and "DATA_ENCRYPTION_KEY" in r.json()["detail"]


def test_delete_account_removes_only_my_data(client, google_on, db):
    admin, friend = _two_users(client)
    client.post("/api/words", json={"surface": "犬", "hiragana": "いぬ"}, cookies=admin)
    client.post("/api/words", json={"surface": "鳥", "hiragana": "とり"}, cookies=friend)
    assert client.post("/api/account/delete", json={"confirm": "틀림"}, cookies=friend).status_code == 400
    assert client.post("/api/account/delete", json={"confirm": "회원 탈퇴"}, cookies=admin).status_code == 400
    assert client.post("/api/account/delete", json={"confirm": "회원 탈퇴"}, cookies=friend).status_code == 200
    assert client.get("/api/words", cookies=friend).status_code == 401
    with all_users():
        assert db.scalar(select(func.count(Word.id))) == 1
        assert db.scalar(select(func.count(User.id))) == 1


def test_unscoped_access_sees_nothing(db):
    """사용자 정보 없이 조회하면 사용자 데이터가 하나도 보이지 않는다(실수 방지)."""
    from app.tenancy import current_user_id
    db.add(Word(surface="猫", lemma="猫", pos="noun", lemma_norm="猫", reading_norm="ねこ"))
    db.commit()
    token = current_user_id.set(None)
    try:
        assert db.scalars(select(Word)).all() == []
    finally:
        current_user_id.reset(token)
    assert len(db.scalars(select(Word)).all()) == 1


def test_migration_moves_existing_data_to_admin(tmp_path):
    from alembic import command
    from app.migrate import alembic_config
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "7c1e2d9a4b10")  # 여러 사용자 지원 이전
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO words (id, surface, lemma, pos, favorite, sense_group, lemma_norm, reading_norm,"
                       " status, proficiency, study_count, correct_count, wrong_count, streak, field_origins,"
                       " user_edited, extra) VALUES (5,'猫','猫','noun',0,0,'猫','ねこ','unlearned',0,0,0,0,0,'{}','[]','{}')"))
        c.execute(text("INSERT INTO tags (name) VALUES ('동물')"))
        c.execute(text("INSERT INTO settings (key, value) VALUES ('theme', '\"dark\"')"))
    eng.dispose()
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    with eng.connect() as c:
        assert c.execute(text("SELECT id, user_id FROM words")).all() == [(5, 1)]
        assert c.execute(text("SELECT user_id FROM tags")).scalar() == 1
        assert c.execute(text("SELECT user_id FROM settings")).scalar() == 1
        assert c.execute(text("SELECT id, is_admin FROM users")).all() == [(1, 1)]
        # 다른 사용자는 같은 태그 이름을 쓸 수 있다
        c.execute(text("INSERT INTO users (id, is_admin, is_active, session_version) VALUES (2, 0, 1, 1)"))
        c.execute(text("INSERT INTO tags (user_id, name) VALUES (2, '동물')"))
    eng.dispose()


def test_get_by_id_and_bulk_respect_owner(client, google_on, engine):
    from sqlalchemy.orm import Session
    from app.tenancy import as_user
    admin, friend = _two_users(client)
    aid = client.post("/api/words", json={"surface": "空", "hiragana": "そら"}, cookies=admin).json()["id"]
    fb = client.post("/api/wordbooks", json={"name": "내 단어장"}, cookies=friend).json()["id"]
    fid = client.get("/api/account", cookies=friend).json()["id"]
    with Session(engine) as s, as_user(fid):
        assert s.get(Word, aid) is None  # 기본키로 직접 가져와도 남의 단어는 안 보임
    # 다른 사람 단어를 내 단어장·태그에 끼워 넣을 수 없다
    r = client.post("/api/words/bulk", json={"word_ids": [aid], "action": "add_to_wordbook", "wordbook_id": fb},
                    cookies=friend)
    assert r.json()["affected"] == 0
    r = client.post("/api/words/bulk", json={"word_ids": [aid], "action": "add_tags", "tags": ["x"]}, cookies=friend)
    assert r.json()["affected"] == 0
    r = client.post("/api/words/bulk", json={"word_ids": [aid], "action": "delete"}, cookies=friend)
    assert r.json()["affected"] == 0
    assert client.get(f"/api/words/{aid}", cookies=admin).status_code == 200
    r = client.post("/api/study/review", json={"word_id": aid, "rating": 3}, cookies=friend)
    assert r.status_code == 404 and "찾을 수 없" in r.json()["detail"]
    assert client.post("/api/study/review", json={"word_id": aid, "rating": 3}, cookies=admin).status_code == 200
