"""FastAPI 앱 진입점."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app import auth
from app.accounts import require_user
from app.ai.errors import AIError
from app.config import get_settings
from app.routers import auth as auth_router
from app.routers import collections, conjugation, manage, practice, scan, songs, study, words
from app.services.words import NotFoundError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("kotoba")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.run_migrations_on_startup:
        from app.migrate import upgrade
        upgrade()
    # API Key 값은 절대 로그에 남기지 않는다 (사용 가능 여부만)
    log.info("AI 기능: %s", "사용 가능" if settings.ai_enabled else "비활성화 (GEMINI_API_KEY 미설정)")
    mode = settings.auth_mode
    log.info("로그인: %s", {"google": "구글 로그인(초대 코드 가입)", "password": "관리자 비밀번호",
                          "none": "없음(내 PC 전용 모드)"}[mode])
    if mode == "none" and settings.require_login:
        raise RuntimeError("REQUIRE_LOGIN 이 켜져 있는데 로그인 설정(GOOGLE_CLIENT_ID 또는 APP_PASSWORD_HASH)이 없습니다.")
    if mode == "google" and not settings.admin_email.strip():
        log.warning("ADMIN_EMAIL 이 없어 관리자 계정을 구글 계정과 연결할 수 없습니다.")
    yield


app = FastAPI(title="Kotoba Note API", version="0.1.0", lifespan=lifespan)

ALLOWED_ORIGINS = sorted({o.rstrip("/") for o in (get_settings().frontend_origin, get_settings().pages_origin,
                                                    "http://127.0.0.1:5173", "http://localhost:5173") if o and o.strip()})
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# 로그인 없이 부를 수 있는 API
PUBLIC_API = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/google", "/api/auth/logout"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",  # 구글 로그인 버튼이 출처(주소의 앞부분)만 확인할 수 있게
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
}


def _same_origin(request: Request, origin: str) -> bool:
    """화면과 API를 같은 주소에서 제공할 때(클라우드) 그 주소를 허용. 프록시가 넘겨 준 원래 주소 기준."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    return bool(host) and origin == f"{proto}://{host.split(',')[0].strip()}"


@app.middleware("http")
async def _guard(request: Request, call_next):
    """① 다른 웹사이트가 데이터를 바꾸는 요청(CSRF)을 거절한다. 브라우저는 교차 출처 POST·DELETE 등에 Origin 을 붙이므로
    허용 목록·같은 주소가 아니면 403. (Origin 이 없는 요청 = curl·테스트 등 브라우저 밖 도구는 허용)
    ② 로그인이 켜져 있으면 공개 API 외에는 서명이 맞는 세션 쿠키가 있어야 한다(사용자 확인은 require_user).
    ③ 보안 응답 헤더를 붙인다."""
    origin = (request.headers.get("origin") or "").rstrip("/")
    if (request.method not in SAFE_METHODS and origin and origin not in ALLOWED_ORIGINS
            and not _same_origin(request, origin)):
        log.warning("허용되지 않은 출처의 요청을 거절했습니다: %s %s", request.method, request.url.path)
        return JSONResponse(status_code=403, content={"detail": "허용되지 않은 출처에서 온 요청이라 거절했습니다. 코토바 노트 화면에서 다시 시도해 주세요."})
    path = request.url.path
    if (get_settings().auth_required and path.startswith("/api/") and path not in PUBLIC_API
            and request.method != "OPTIONS" and not auth.parse_token(request.cookies.get(auth.COOKIE))):
        return JSONResponse(status_code=401, content={"detail": "로그인이 필요합니다."})
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(AIError)
async def _ai_error(_: Request, exc: AIError):
    # AI 장애는 해당 기능만 실패시키고 앱 전체는 계속 동작한다
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "error_type": type(exc).__name__})


@app.exception_handler(NotFoundError)
async def _not_found(_: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


_FIELD_KO = {"surface": "일본어 표기", "meaning": "뜻", "name": "이름", "sentence": "예문"}


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    msgs = []
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
        field = _FIELD_KO.get(loc[-1], loc[-1]) if loc else "입력값"
        msgs.append(f"{field}: {err.get('msg', '올바르지 않은 값')}")
    return JSONResponse(status_code=422, content={"detail": "입력값을 확인해 주세요. " + " / ".join(msgs[:5])})


@app.exception_handler(Exception)
async def _unhandled(_: Request, exc: Exception):
    log.exception("처리되지 않은 오류: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "서버 내부 오류가 발생했습니다. 잠시 후 다시 시도하거나 서버 로그를 확인해 주세요."})


app.include_router(auth_router.router)
app.include_router(auth_router.meta_router)
app.include_router(auth_router.account_router)
app.include_router(auth_router.admin_router)
# 사용자 데이터 API: 요청마다 로그인 사용자를 확인하고, 그 사용자의 데이터만 보이게 한다
for _r in (collections.router, words.router, scan.router, songs.router, study.router, conjugation.router,
           practice.router, manage.router):
    app.include_router(_r, dependencies=[Depends(require_user)])


# ───────────── 화면(빌드된 frontend/dist) 제공 — 클라우드 배포용 ─────────────

def _mount_frontend() -> None:
    static = get_settings().resolved_static_dir.resolve()
    if not get_settings().serve_frontend:
        return
    if not (static / "index.html").is_file():
        log.warning("SERVE_FRONTEND 가 켜져 있지만 %s 에 index.html 이 없습니다.", static)
        return
    index = static / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def _spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, detail="없는 API 주소입니다.")
        target = (static / full_path).resolve() if full_path else index
        if full_path and target.is_relative_to(static) and target.is_file():
            # 해시가 붙은 빌드 파일은 오래 캐시, 그 외(아이콘·manifest)는 짧게
            cache = "public, max-age=31536000, immutable" if full_path.startswith("assets/") else "public, max-age=3600"
            return FileResponse(target, headers={"Cache-Control": cache})
        # 화면 안 주소(/words/3 등)는 앱 첫 화면을 돌려주고 React Router 가 처리한다
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


_mount_frontend()
