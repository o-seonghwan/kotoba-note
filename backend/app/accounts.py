"""사용자 계정: 구글 로그인 확인, 초대 코드, 가입, 사용자별 Gemini Key 암호화 보관, 요청별 사용자 확인."""
from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.ai.service import current_ai_key
from app.config import get_settings
from app.database import get_db
from app.models import Invite, User
from app.tenancy import LOCAL_USER_ID, current_user_id

log = logging.getLogger("kotoba.accounts")


def utcnow() -> datetime:
    """DB 에는 UTC 기준 시각(시간대 정보 없이)을 저장한다(created_at 의 CURRENT_TIMESTAMP 와 같은 기준)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AccountError(Exception):
    def __init__(self, message: str, code: str = "error", status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


# ───────────── 요청별 사용자 ─────────────

@dataclass(frozen=True)
class CurrentUser:
    id: int
    is_admin: bool
    name: str | None
    email: str | None


async def require_user(request: Request, db: Session = Depends(get_db)) -> CurrentUser:
    """모든 사용자 API 앞에서 실행: 로그인 사용자 확인 → 데이터 범위·AI Key 를 이 요청에 고정한다."""
    s = get_settings()
    if s.auth_mode == "none":
        uid, sv = LOCAL_USER_ID, None
    else:
        parsed = auth.parse_token(request.cookies.get(auth.COOKIE))
        if not parsed:
            raise HTTPException(401, detail="로그인이 필요합니다.")
        uid, sv = parsed
    user = db.get(User, uid)
    if user is None or not user.is_active or (sv is not None and user.session_version != sv):
        raise HTTPException(401, detail="로그인이 필요합니다.")
    current_user_id.set(user.id)
    current_ai_key.set(ai_key_for(user))
    request.state.user_id = user.id
    return CurrentUser(user.id, user.is_admin, user.name, user.email)


def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(403, detail="관리자만 사용할 수 있는 기능입니다.")
    return user


# ───────────── 구글 로그인 ─────────────

@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str | None


def verify_google(credential: str) -> GoogleIdentity:
    """구글이 발급한 ID 토큰을 확인한다(서명·발급자·대상(Client ID)·만료·이메일 인증). 테스트에서는 바꿔 끼운다."""
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    client_id = get_settings().google_client_id.strip()
    try:
        info = id_token.verify_oauth2_token(credential, g_requests.Request(), client_id)
    except ValueError as e:
        log.info("구글 토큰 확인 실패: %s", type(e).__name__)
        raise AccountError("구글 로그인 정보를 확인하지 못했습니다. 다시 시도해 주세요.", "invalid_token", 401)
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise AccountError("구글 로그인 정보를 확인하지 못했습니다.", "invalid_token", 401)
    if not info.get("email_verified"):
        raise AccountError("이메일 인증이 끝난 구글 계정만 사용할 수 있습니다.", "unverified", 403)
    return GoogleIdentity(sub=str(info["sub"]), email=str(info.get("email", "")).lower(), name=info.get("name"))


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def login_or_signup(db: Session, ident: GoogleIdentity, invite_code: str | None) -> User:
    """구글 계정으로 로그인. 처음이면 ① ADMIN_EMAIL 이면 관리자(1번 사용자)와 연결 ② 아니면 초대 코드로 가입."""
    now = utcnow()
    user = db.scalar(select(User).where(User.google_sub == ident.sub))
    if user:
        if not user.is_active:
            raise AccountError("사용이 중지된 계정입니다. 관리자에게 문의해 주세요.", "disabled", 403)
        user.email, user.name, user.last_login_at = ident.email, ident.name or user.name, now
        return user

    admin_email = get_settings().admin_email.strip().lower()
    owner = db.get(User, LOCAL_USER_ID)
    if admin_email and ident.email == admin_email and owner is not None and owner.google_sub is None:
        owner.google_sub, owner.email, owner.name, owner.is_admin, owner.last_login_at = (
            ident.sub, ident.email, ident.name or owner.name, True, now)
        log.info("관리자 계정을 구글 계정과 연결했습니다.")
        return owner

    if not invite_code or not invite_code.strip():
        raise AccountError("처음 오셨네요. 관리자에게 받은 초대 코드를 입력해 주세요.", "invite_required", 403)
    inv = db.scalar(select(Invite).where(Invite.code_hash == _hash_code(invite_code)))
    if (inv is None or inv.revoked or inv.used_count >= inv.max_uses
            or (inv.expires_at is not None and inv.expires_at < now)):
        raise AccountError("초대 코드가 맞지 않거나 이미 사용·만료되었습니다.", "invite_invalid", 403)
    inv.used_count += 1
    user = User(google_sub=ident.sub, email=ident.email, name=ident.name, is_admin=False, is_active=True,
                session_version=1, invite_id=inv.id, last_login_at=now)
    db.add(user)
    db.flush()
    log.info("새 사용자가 초대 코드로 가입했습니다: id=%s", user.id)
    return user


# ───────────── 초대 코드 ─────────────

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 헷갈리는 0·O·1·I 제외


def create_invite(db: Session, admin_id: int, note: str | None, max_uses: int, days: int | None) -> tuple[Invite, str]:
    code = "-".join("".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(3))
    inv = Invite(code_hash=_hash_code(code), code_hint=code[-4:], note=(note or "").strip()[:100] or None,
                 max_uses=max_uses, used_count=0, revoked=False, created_by=admin_id,
                 expires_at=utcnow() + timedelta(days=days) if days else None)
    db.add(inv)
    db.flush()
    return inv, code


# ───────────── 사용자별 Gemini Key 암호화 ─────────────

def _cipher() -> AESGCM:
    k = get_settings().data_encryption_key
    raw = k.get_secret_value().strip() if k else ""
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise AccountError("서버에 DATA_ENCRYPTION_KEY(64자리 16진수)가 설정되지 않아 Key를 저장할 수 없습니다. 관리자에게 알려 주세요.",
                           "no_encryption_key", 503)
    return AESGCM(key)


def encrypt_key(plain: str, user_id: int) -> str:
    nonce = secrets.token_bytes(12)
    ct = _cipher().encrypt(nonce, plain.encode(), f"user:{user_id}".encode())
    return "v1:" + base64.b64encode(nonce + ct).decode()


def decrypt_key(blob: str, user_id: int) -> str | None:
    try:
        raw = base64.b64decode(blob.split(":", 1)[1])
        return _cipher().decrypt(raw[:12], raw[12:], f"user:{user_id}".encode()).decode()
    except Exception as e:  # 키가 바뀌었거나 손상: Key 없음으로 처리
        log.warning("Gemini Key 복호화 실패(사용자 %s): %s", user_id, type(e).__name__)
        return None


def set_user_key(db: Session, user: User, plain: str | None) -> None:
    if plain is None or not plain.strip():
        user.gemini_key_enc, user.gemini_key_hint = None, None
        return
    plain = plain.strip()
    if len(plain) < 20 or len(plain) > 200 or any(c.isspace() for c in plain):
        raise AccountError("Gemini API Key 형식이 올바르지 않습니다. AI Studio에서 복사한 값을 그대로 붙여 넣어 주세요.")
    user.gemini_key_enc, user.gemini_key_hint = encrypt_key(plain, user.id), plain[-4:]


def ai_key_for(user: User) -> str | None:
    """사용자 본인 Key 가 있으면 그것, 없으면 관리자만 서버 Key(GEMINI_API_KEY)."""
    if user.gemini_key_enc:
        k = decrypt_key(user.gemini_key_enc, user.id)
        if k:
            return k
    s = get_settings()
    if user.is_admin and s.ai_enabled:
        return s.gemini_api_key.get_secret_value().strip()
    return None
