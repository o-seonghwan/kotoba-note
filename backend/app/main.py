"""FastAPI 앱 진입점."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.errors import AIError
from app.config import get_settings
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
)


@app.middleware("http")
async def _block_foreign_origin(request: Request, call_next):
    """다른 웹사이트가 로컬 서버로 데이터를 바꾸는 요청(CSRF)을 보내지 못하게 막는다.
    브라우저는 교차 출처 POST·DELETE 등에 Origin 헤더를 붙이므로, 허용 목록에 없으면 거절한다.
    (Origin 이 없는 요청 = curl·테스트 클라이언트 등 브라우저 밖 도구는 그대로 허용)"""
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and origin.rstrip("/") not in ALLOWED_ORIGINS:
        log.warning("허용되지 않은 출처의 요청을 거절했습니다: %s %s", request.method, request.url.path)
        return JSONResponse(status_code=403, content={"detail": "허용되지 않은 출처에서 온 요청이라 거절했습니다. 코토바 노트 화면에서 다시 시도해 주세요."})
    response = await call_next(request)
    # GitHub Pages(https) 화면이 내 PC(127.0.0.1)로 요청할 때 브라우저의 로컬 네트워크 접근 사전 확인에 응답한다(허용 출처만)
    if (request.method == "OPTIONS" and origin and origin.rstrip("/") in ALLOWED_ORIGINS
            and request.headers.get("access-control-request-private-network") == "true"):
        response.headers["Access-Control-Allow-Private-Network"] = "true"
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


app.include_router(collections.router)
app.include_router(words.router)
app.include_router(scan.router)
app.include_router(songs.router)
app.include_router(study.router)
app.include_router(conjugation.router)
app.include_router(practice.router)
app.include_router(manage.router)
