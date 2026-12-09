# 코토바 노트 클라우드 이미지: 화면(React 빌드) + API(FastAPI)를 한 주소에서 제공한다.
# 비밀값(GEMINI_API_KEY, APP_PASSWORD_HASH, SESSION_SECRET)은 이미지에 넣지 않고 Railway Variables 로만 전달한다.

# ── 1) 화면 빌드 ──
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── 2) 서버 ──
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/static

# 데이터는 영구 디스크(Railway Volume, /data)에 둔다. 디스크가 없으면 재배포 때 데이터가 사라진다.
ENV SERVE_FRONTEND=true \
    STATIC_DIR=/app/static \
    DATABASE_URL=sqlite:////data/kotoba.db \
    BACKUP_DIR=/data/backups \
    REQUIRE_LOGIN=true

EXPOSE 8000
# Railway 가 PORT 를 넣어 준다. 프록시 뒤라 원래 주소·https 여부를 X-Forwarded-* 헤더로 받는다.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
