"""DB 마이그레이션 실행. 스키마를 바꾸기 전에 SQLite 파일을 backups/ 에 자동 복사해 데이터 손실을 막는다."""
from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from app.config import BACKEND_DIR, get_settings

log = logging.getLogger("kotoba.migrate")


def alembic_config(url: str | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url or get_settings().resolved_database_url)
    return cfg


def _pending(cfg: Config, url: str) -> bool:
    head = ScriptDirectory.from_config(cfg).get_current_head()
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
    finally:
        eng.dispose()
    return current != head


def upgrade(url: str | None = None) -> None:
    url = url or get_settings().resolved_database_url
    cfg = alembic_config(url)
    if not _pending(cfg, url):
        return
    if url.startswith("sqlite:///"):
        db_file = Path(url.replace("sqlite:///", "", 1))
        if db_file.exists() and db_file.stat().st_size > 0:
            backup_dir = get_settings().resolved_backup_dir
            backup_dir.mkdir(parents=True, exist_ok=True)
            target = backup_dir / f"pre-migration-{datetime.now():%Y%m%d-%H%M%S}.db"
            shutil.copy2(db_file, target)
            log.info("마이그레이션 전 백업: %s", target.name)
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    upgrade()
    print("데이터베이스가 최신 스키마입니다.")
