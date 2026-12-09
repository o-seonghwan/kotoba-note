"""로그인·회원가입·내 계정·관리자 API.

로그인 방식(설정으로 결정):
- google   : GOOGLE_CLIENT_ID 설정 시. 구글 계정으로 로그인, 처음이면 초대 코드로 가입(ADMIN_EMAIL 은 관리자).
- password : APP_PASSWORD_HASH 만 설정 시. 관리자 1명 비밀번호 로그인(예전 방식).
- none     : 둘 다 없음. 내 PC 전용, 로그인 없이 1번 사용자로 동작.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import accounts, auth
from app.accounts import AccountError, CurrentUser, require_admin, require_user
from app.config import get_settings
from app.database import get_db
from app.models import Invite, User, Word
from app.tenancy import LOCAL_USER_ID, all_users

router = APIRouter(prefix="/api/auth", tags=["auth"])
account_router = APIRouter(prefix="/api/account", tags=["account"], dependencies=[Depends(require_user)])
admin_router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class GoogleBody(BaseModel):
    credential: str = Field(min_length=10, max_length=5000)
    invite_code: str | None = Field(default=None, max_length=40)


def is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.split(",")[0].strip() == "https"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _set_session(request: Request, response: Response, user: User) -> None:
    s = get_settings()
    response.set_cookie(auth.COOKIE, auth.make_token(user.id, user.session_version), max_age=s.session_days * 86400,
                        httponly=True, secure=is_https(request), samesite="lax", path="/")


def _me(user: User) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email, "is_admin": user.is_admin,
            "has_gemini_key": bool(user.gemini_key_enc), "gemini_key_hint": user.gemini_key_hint,
            "ai_available": accounts.ai_key_for(user) is not None,
            "uses_server_key": not user.gemini_key_enc and user.is_admin and get_settings().ai_enabled}


def _user_from_cookie(request: Request, db: Session) -> User | None:
    s = get_settings()
    if s.auth_mode == "none":
        return db.get(User, LOCAL_USER_ID)
    parsed = auth.parse_token(request.cookies.get(auth.COOKIE))
    if not parsed:
        return None
    user = db.get(User, parsed[0])
    if user is None or not user.is_active or user.session_version != parsed[1]:
        return None
    return user


def _check_lock(request: Request) -> str:
    ip = client_ip(request)
    wait = auth.locked_for(ip)
    if wait:
        raise HTTPException(429, detail=f"여러 번 실패해 잠시 잠겼습니다. 약 {wait // 60 + 1}분 뒤 다시 시도해 주세요.")
    return ip


@router.get("/status")
def status(request: Request, db: Session = Depends(get_db)):
    s = get_settings()
    user = _user_from_cookie(request, db)
    return {"auth_mode": s.auth_mode, "auth_required": s.auth_required, "authenticated": user is not None,
            "google_client_id": s.google_client_id.strip() or None,
            "user": _me(user) if user else None}


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """관리자 비밀번호 로그인(password 방식에서만)."""
    s = get_settings()
    if s.auth_mode == "none":
        return {"ok": True, "auth_required": False}
    if s.auth_mode != "password":
        raise HTTPException(400, detail="이 서버는 구글 계정으로 로그인합니다.")
    ip = _check_lock(request)
    ok = await run_in_threadpool(auth.verify_password, body.password, s.app_password_hash.get_secret_value())
    if not ok:
        auth.record_fail(ip)
        raise HTTPException(401, detail="비밀번호가 맞지 않습니다.")
    auth.clear_fails(ip)
    user = db.get(User, LOCAL_USER_ID)
    if user is None or not user.is_active:
        raise HTTPException(503, detail="관리자 계정을 찾을 수 없습니다. 서버 로그를 확인해 주세요.")
    user.last_login_at = accounts.utcnow()
    db.commit()
    _set_session(request, response, user)
    return {"ok": True, "auth_required": True}


@router.post("/google")
async def google_login(body: GoogleBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """구글 로그인. 처음 오는 사람은 초대 코드가 있어야 가입된다."""
    if get_settings().auth_mode != "google":
        raise HTTPException(400, detail="이 서버에는 구글 로그인이 설정되어 있지 않습니다.")
    ip = _check_lock(request)
    try:
        ident = await run_in_threadpool(accounts.verify_google, body.credential)
        user = accounts.login_or_signup(db, ident, body.invite_code)
        db.commit()
    except AccountError as e:
        db.rollback()
        if e.code in ("invite_invalid", "invalid_token"):
            auth.record_fail(ip)
        return JSONResponse(status_code=e.status, content={"detail": str(e), "code": e.code})
    auth.clear_fails(ip)
    _set_session(request, response, user)
    return {"ok": True, "user": _me(user)}


@router.post("/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(auth.COOKIE, path="/", secure=is_https(request), httponly=True, samesite="lax")
    return {"ok": True}


# ───────────── 공개 상태 확인 (배포 상태 점검용, 로그인 불필요) ─────────────

meta_router = APIRouter(prefix="/api", tags=["meta"])


@meta_router.get("/health")
def health(request: Request, db: Session = Depends(get_db)):
    from app.ai.service import _provider_override
    from app.nlp import morph
    s = get_settings()
    user = _user_from_cookie(request, db)
    enabled = _provider_override is not None or (user is not None and accounts.ai_key_for(user) is not None)
    return {"status": "ok", "ai_enabled": enabled, "ai_model": s.gemini_model if enabled else None,
            "morph_available": morph.available(), "max_upload_mb": s.max_upload_mb}


# ───────────── 내 계정 ─────────────

class KeyBody(BaseModel):
    api_key: str = Field(min_length=1, max_length=200)


class DeleteAccountBody(BaseModel):
    confirm: str


CONFIRM_DELETE_ACCOUNT = "회원 탈퇴"


@account_router.get("")
def me(cu: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    return _me(db.get(User, cu.id))


@account_router.put("/gemini-key")
def set_key(body: KeyBody, cu: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    user = db.get(User, cu.id)
    try:
        accounts.set_user_key(db, user, body.api_key)
    except AccountError as e:
        raise HTTPException(e.status, detail=str(e))
    db.commit()
    return _me(user)


@account_router.delete("/gemini-key")
def delete_key(cu: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    user = db.get(User, cu.id)
    accounts.set_user_key(db, user, None)
    db.commit()
    return _me(user)


@account_router.post("/logout-all")
def logout_all(request: Request, response: Response, cu: CurrentUser = Depends(require_user),
               db: Session = Depends(get_db)):
    """모든 기기에서 로그아웃(세션 버전을 올려 기존 로그인을 모두 무효화)."""
    user = db.get(User, cu.id)
    user.session_version += 1
    db.commit()
    response.delete_cookie(auth.COOKIE, path="/", secure=is_https(request), httponly=True, samesite="lax")
    return {"ok": True}


@account_router.post("/delete")
def delete_account(body: DeleteAccountBody, request: Request, response: Response,
                   cu: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    """회원 탈퇴: 내 계정과 내 모든 데이터(단어·학습 기록·노래 등)를 지운다. 관리자는 탈퇴할 수 없다."""
    if body.confirm.strip() != CONFIRM_DELETE_ACCOUNT:
        raise HTTPException(400, detail=f"확인 문구 '{CONFIRM_DELETE_ACCOUNT}'를 정확히 입력해 주세요.")
    if cu.is_admin:
        raise HTTPException(400, detail="관리자 계정은 탈퇴할 수 없습니다.")
    _delete_user(db, cu.id)
    response.delete_cookie(auth.COOKIE, path="/", secure=is_https(request), httponly=True, samesite="lax")
    return {"ok": True}


def _delete_user(db: Session, user_id: int) -> None:
    # 사용자 데이터 테이블은 모두 users.id 에 ON DELETE CASCADE 로 묶여 있어 함께 지워진다
    with all_users():
        db.execute(delete(User).where(User.id == user_id))
    db.commit()


# ───────────── 관리자: 사용자·초대 코드 ─────────────

class InviteBody(BaseModel):
    note: str | None = Field(default=None, max_length=100)
    max_uses: int = Field(default=1, ge=1, le=100)
    days: int | None = Field(default=14, ge=1, le=365)


class UserPatch(BaseModel):
    is_active: bool


def _invite_out(inv: Invite) -> dict:
    now = accounts.utcnow()
    state = ("revoked" if inv.revoked else "used_up" if inv.used_count >= inv.max_uses
             else "expired" if inv.expires_at and inv.expires_at < now else "active")
    return {"id": inv.id, "hint": inv.code_hint, "note": inv.note, "max_uses": inv.max_uses,
            "used_count": inv.used_count, "expires_at": inv.expires_at, "created_at": inv.created_at, "state": state}


@admin_router.get("/users")
def list_users(db: Session = Depends(get_db)):
    users = db.scalars(select(User).order_by(User.id)).all()
    with all_users():
        counts = dict(db.execute(select(Word.user_id, func.count(Word.id)).group_by(Word.user_id)).all())
    return {"items": [{"id": u.id, "name": u.name, "email": u.email, "is_admin": u.is_admin,
                       "is_active": u.is_active, "created_at": u.created_at, "last_login_at": u.last_login_at,
                       "word_count": counts.get(u.id, 0), "has_gemini_key": bool(u.gemini_key_enc)} for u in users]}


@admin_router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, cu: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, detail="사용자를 찾을 수 없습니다.")
    if user.is_admin:
        raise HTTPException(400, detail="관리자 계정은 중지할 수 없습니다.")
    user.is_active = body.is_active
    if not body.is_active:
        user.session_version += 1  # 바로 로그아웃
    db.commit()
    return {"ok": True}


@admin_router.post("/users/{user_id}/delete")
def admin_delete_user(user_id: int, body: DeleteAccountBody, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, detail="사용자를 찾을 수 없습니다.")
    if user.is_admin:
        raise HTTPException(400, detail="관리자 계정은 삭제할 수 없습니다.")
    if body.confirm.strip() != "사용자 삭제":
        raise HTTPException(400, detail="확인 문구 '사용자 삭제'를 정확히 입력해 주세요.")
    _delete_user(db, user_id)
    return {"ok": True}


@admin_router.get("/invites")
def list_invites(db: Session = Depends(get_db)):
    return {"items": [_invite_out(i) for i in db.scalars(select(Invite).order_by(Invite.id.desc())).all()]}


@admin_router.post("/invites", status_code=201)
def create_invite(body: InviteBody, cu: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    inv, code = accounts.create_invite(db, cu.id, body.note, body.max_uses, body.days)
    db.commit()
    return {**_invite_out(inv), "code": code}  # 코드 원문은 이 응답에서 한 번만 보여 준다


@admin_router.delete("/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, db: Session = Depends(get_db)):
    inv = db.get(Invite, invite_id)
    if inv is None:
        raise HTTPException(404, detail="초대 코드를 찾을 수 없습니다.")
    inv.revoked = True
    db.commit()
