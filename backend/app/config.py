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
    # (선택) 다른 주소에서 연 화면을 허용할 때만 설정. 클라우드에서는 화면과 API가 같은 주소라 필요 없다.
    pages_origin: str = ""

    # ── 클라우드 배포 ──
    # 백업 폴더. 비우면 backend/backups. 클라우드에서는 영구 디스크 경로(/data/backups)로 지정한다.
    backup_dir: str = ""
    # ── 로그인 ──
    # 구글 로그인(여러 사용자): GOOGLE_CLIENT_ID 가 있으면 켜진다. 새 사용자는 초대 코드가 있어야 가입할 수 있다.
    google_client_id: str = ""
    # 이 이메일로 처음 구글 로그인한 계정이 관리자(기존 데이터의 소유자, 1번 사용자)가 된다
    admin_email: str = ""
    # (예전 방식) 관리자 1명용 비밀번호 로그인. GOOGLE_CLIENT_ID 가 없을 때만 쓴다.
    app_password_hash: SecretStr | None = None
    session_secret: SecretStr | None = None
    session_days: int = Field(default=30, ge=1, le=365)
    # 사용자별 Gemini Key 를 암호화하는 서버 비밀키(64자리 16진수). scripts\make-secrets.bat 으로 만든다.
    data_encryption_key: SecretStr | None = None
    # 클라우드(Docker)에서는 true: 로그인 설정이 없으면 API를 열지 않는다(실수로 공개되는 것을 막음)
    require_login: bool = False
    # 빌드된 화면(frontend/dist)을 이 서버에서 함께 제공할지. Docker 이미지에서는 켠다.
    serve_frontend: bool = False
    static_dir: str = ""

    # 테스트에서는 시작 시 마이그레이션을 건너뛴다
    run_migrations_on_startup: bool = True

    @property
    def auth_mode(self) -> str:
        """google(여러 사용자) / password(관리자 1명) / none(내 PC 전용, 로그인 없음)"""
        if self.google_client_id.strip():
            return "google"
        if self.app_password_hash and self.app_password_hash.get_secret_value().strip():
            return "password"
        return "none"

    @property
    def auth_required(self) -> bool:
        return self.auth_mode != "none"

    @property
    def resolved_backup_dir(self) -> Path:
        return Path(self.backup_dir) if self.backup_dir.strip() else BACKEND_DIR / "backups"

    @property
    def resolved_static_dir(self) -> Path:
        return Path(self.static_dir) if self.static_dir.strip() else BACKEND_DIR.parent / "frontend" / "dist"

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
