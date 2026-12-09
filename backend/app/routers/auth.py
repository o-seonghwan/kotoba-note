"""로그인 API (1인용). APP_PASSWORD_HASH 가 없으면 로그인 없이 쓴다(내 PC 전용 모드)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import auth
from app.config import get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.split(",")[0].strip() == "https"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/status")
def status(request: Request):
    required = get_settings().auth_required
    return {"auth_required": required,
            "authenticated": (not required) or auth.check_token(request.cookies.get(auth.COOKIE))}


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response):
    s = get_settings()
    if not s.auth_required:
        return {"ok": True, "auth_required": False}
    ip = client_ip(request)
    wait = auth.locked_for(ip)
    if wait:
        raise HTTPException(429, detail=f"비밀번호를 여러 번 틀려 잠시 잠겼습니다. 약 {wait // 60 + 1}분 뒤 다시 시도해 주세요.")
    ok = await run_in_threadpool(auth.verify_password, body.password, s.app_password_hash.get_secret_value())
    if not ok:
        auth.record_fail(ip)
        raise HTTPException(401, detail="비밀번호가 맞지 않습니다.")
    auth.clear_fails(ip)
    response.set_cookie(auth.COOKIE, auth.make_token(), max_age=s.session_days * 86400, httponly=True,
                        secure=is_https(request), samesite="lax", path="/")
    return {"ok": True, "auth_required": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(auth.COOKIE, path="/", secure=is_https(request), httponly=True, samesite="lax")
    return {"ok": True}
