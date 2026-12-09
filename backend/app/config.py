"""환경변수 기반 설정. API Key 등 민감 정보는 .env 에서만 읽는다."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    gemini_api_key: SecretStr | None = None
    # 2026-12 공식 문서(aistudio.google.com/docs/models) 기준 신규 프로젝트 권장 모델.
    # gemini-2.5-flash 는 지원 중단(deprecated)되어 기본값에서 제외했다.
    gemini_model: str = "gemini-4-hydrogen"
    ai_timeout_seconds: float = Field(default=60, gt=0, le=600)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    ai_max_calls_per_minute: int = Field(default=15, ge=1, le=600)

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'kotoba.db').as_posix()}"
    max_upload_mb: int = Field(default=10, ge=1, le=50)
    frontend_origin: str = "http://localhost:5173"
    # GitHub Pages 로 연 화면의 출처(주소의 https://사용자명.github.io 부분). 비우면 Pages 화면을 허용하지 않는다.
    pages_origin: str = "https://o-seonghwan.github.io"

    # 테스트에서는 시작 시 마이그레이션을 건너뛴다
    run_migrations_on_startup: bool = True

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip())

    @property
    def resolved_database_url(self) -> str:
        """sqlite 상대경로(./data/..)를 backend 폴더 기준 절대경로로 바꾼다."""
        url = self.database_url
        prefix = "sqlite:///./"
        if url.startswith(prefix):
            return f"sqlite:///{(BACKEND_DIR / url[len(prefix):]).as_posix()}"
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
