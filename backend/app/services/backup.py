"""전체 DB 백업·복구, 단어장 초기화·학습 기록 초기화 (SQLite 전용).

- 백업은 SQLite 온라인 백업 API로 만든다 → 서버가 켜져 있어도 일관된 사본이 된다.
- 복구 전·초기화 전에는 현재 DB를 자동으로 백업한다(pre-restore-*, pre-reset-*).
- 복구할 파일은 임시 사본에서 검사(무결성·필수 테이블·스키마 버전)하고, 오래된 버전이면 사본을 먼저 업그레이드한다.
- 백업 파일 이름은 정해진 형식만 허용해 경로 조작을 막는다.
"""
from __future__ import annotations

import re
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import delete, inspect, update
from sqlalchemy.engine import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base
from app.models import (
    DailyLearning, QuizResult, QuizSession, ReviewCard, ReviewLog, ScanHistory, Song, Source, Tag, Word, Wordbook,
)

NAME_RE = re.compile(r"^(manual|pre-restore|pre-reset|pre-migration|uploaded)-\d{8}-\d{6}(-\d+)?\.db$")
KIND_LABEL = {"manual": "직접 백업", "pre-restore": "복구 전 자동 백업", "pre-reset": "초기화 전 자동 백업",
              "pre-migration": "업그레이드 전 자동 백업", "uploaded": "올린 백업 파일"}
SQLITE_MAGIC = b"SQLite format 3\x00"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
CONFIRM_RESET_WORDS = "단어장 초기화"
CONFIRM_RESET_LEARNING = "학습 기록 초기화"
CONFIRM_RESTORE = "복구"


class BackupError(Exception):
    pass


def backup_dir() -> Path:
    d = get_settings().resolved_backup_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_file(engine: Engine) -> Path:
    url = engine.url
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise BackupError("화면에서 하는 백업·복구는 SQLite 데이터베이스에서만 지원합니다.")
    return Path(url.database)


def _new_name(kind: str) -> Path:
    base = f"{kind}-{datetime.now():%Y%m%d-%H%M%S}"
    target, i = backup_dir() / f"{base}.db", 1
    while target.exists():
        target = backup_dir() / f"{base}-{i}.db"
        i += 1
    return target


def _info(p: Path) -> dict:
    kind = next((k for k in KIND_LABEL if p.name.startswith(k + "-")), "manual")
    st = p.stat()
    return {"name": p.name, "size": st.st_size, "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "kind": kind, "kind_label": KIND_LABEL[kind]}


def _copy_sqlite(src: Path, dst: Path) -> None:
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def create_backup(engine: Engine, kind: str = "manual") -> dict:
    src = db_file(engine)
    if not src.exists():
        raise BackupError("데이터베이스 파일이 없습니다.")
    target = _new_name(kind)
    _copy_sqlite(src, target)
    return _info(target)


def list_backups() -> list[dict]:
    files = [p for p in backup_dir().iterdir() if p.is_file() and NAME_RE.match(p.name)]
    return [_info(p) for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)]


def backup_path(name: str) -> Path:
    if not NAME_RE.match(name or ""):
        raise BackupError("백업 파일 이름이 올바르지 않습니다.")
    p = backup_dir() / name
    if not p.is_file():
        raise FileNotFoundError(name)
    return p


def delete_backup(name: str) -> None:
    backup_path(name).unlink()


# ───────────────────────── 검사·복구 ─────────────────────────

def _alembic_cfg(url: str):
    from app.migrate import alembic_config
    cfg = alembic_config(url)
    cfg.attributes["skip_logging"] = True
    return cfg


def inspect_file(path: Path) -> dict:
    """백업 파일 검사. 문제가 있으면 BackupError(한국어 안내)."""
    with open(path, "rb") as f:
        if f.read(16) != SQLITE_MAGIC:
            raise BackupError("코토바 노트 백업 파일(SQLite .db)이 아닙니다.")
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            rev = con.execute("SELECT version_num FROM alembic_version").fetchone()[0] if "alembic_version" in tables else None
            words = con.execute("SELECT COUNT(*) FROM words").fetchone()[0] if "words" in tables else None
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise BackupError("백업 파일을 열 수 없습니다. 손상되었을 수 있습니다.") from e
    if ok != "ok":
        raise BackupError("백업 파일 무결성 검사에 실패했습니다. 손상된 파일입니다.")
    if words is None:
        raise BackupError("단어 테이블이 없는 파일입니다. 코토바 노트 백업이 아닙니다.")
    script = ScriptDirectory.from_config(_alembic_cfg("sqlite://"))
    known = {r.revision for r in script.walk_revisions()}
    if rev is not None and rev not in known:
        raise BackupError("이 앱보다 새로운 버전에서 만든 백업입니다. 앱을 업데이트한 뒤 복구해 주세요.")
    return {"revision": rev, "head": script.get_current_head(), "words": words, "tables": len(tables)}


def _prepare_copy(src: Path, workdir: Path) -> Path:
    """임시 사본을 만들고 스키마를 현재 버전으로 맞춘 뒤 모든 테이블·열이 있는지 확인한다."""
    tmp = workdir / "restore.db"
    _copy_sqlite(src, tmp)
    url = f"sqlite:///{tmp.as_posix()}"
    info = inspect_file(tmp)
    cfg = _alembic_cfg(url)
    if info["revision"] is None:
        _check_schema(url)  # 버전 표시가 없는 파일은 스키마가 완전히 같을 때만 받아들인다
        command.stamp(cfg, "head")
    elif info["revision"] != info["head"]:
        command.upgrade(cfg, "head")
    _check_schema(url)
    return tmp


def _check_schema(url: str) -> None:
    eng = create_engine(url)
    try:
        insp = inspect(eng)
        have = set(insp.get_table_names())
        for t in Base.metadata.sorted_tables:
            if t.name not in have:
                raise BackupError(f"백업 파일에 '{t.name}' 테이블이 없습니다. 코토바 노트 백업이 아니거나 손상되었습니다.")
            cols = {c["name"] for c in insp.get_columns(t.name)}
            missing = [c.name for c in t.columns if c.name not in cols]
            if missing:
                raise BackupError(f"백업 파일의 '{t.name}' 테이블 구조가 다릅니다(없는 열: {', '.join(missing[:3])}).")
    finally:
        eng.dispose()


def restore(engine: Engine, src: Path) -> dict:
    live = db_file(engine)
    with tempfile.TemporaryDirectory(prefix="kotoba-restore-") as wd:
        prepared = _prepare_copy(src, Path(wd))
        info = inspect_file(prepared)
        pre = create_backup(engine, "pre-restore")
        engine.dispose()  # 열린 연결을 모두 닫고 덮어쓴다
        _copy_sqlite(prepared, live)
    engine.dispose()
    return {"restored_words": info["words"], "pre_restore_backup": pre["name"]}


def save_upload(raw: bytes) -> Path:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise BackupError(f"백업 파일이 너무 큽니다(최대 {MAX_UPLOAD_BYTES // 1024 // 1024}MB).")
    if raw[:16] != SQLITE_MAGIC:
        raise BackupError("코토바 노트 백업 파일(SQLite .db)이 아닙니다.")
    target = _new_name("uploaded")
    target.write_bytes(raw)
    try:
        inspect_file(target)
    except BackupError:
        target.unlink(missing_ok=True)
        raise
    return target


# ───────────────────────── 초기화 ─────────────────────────

def reset_words(db: Session) -> dict:
    """단어장 초기화: 단어·단어장·태그·출처·노래·스캔 기록을 지운다. 단어에 딸린 복습 상태·퀴즈 결과도 함께 지워진다.
    설정·날짜별 학습량(daily_learning)·AI 캐시·독해 지문은 남는다."""
    pre = create_backup(db.get_bind(), "pre-reset")
    n = db.query(Word).count()
    db.execute(delete(QuizSession))  # 단어가 없으면 의미 없는 세션(결과는 단어와 함께 삭제)
    db.execute(delete(Word))
    db.execute(delete(Wordbook))
    db.execute(delete(Song))
    db.execute(delete(ScanHistory))
    db.execute(delete(Source))
    db.execute(delete(Tag))
    db.flush()
    return {"deleted_words": n, "pre_reset_backup": pre["name"]}


def reset_learning(db: Session) -> dict:
    """학습 기록 초기화: 복습 상태·복습 기록·퀴즈/시험 기록·날짜별 학습량을 지우고 단어 숙련도를 '미학습'으로 되돌린다.
    단어·단어장·태그·출처는 그대로 둔다."""
    pre = create_backup(db.get_bind(), "pre-reset")
    n = db.query(Word).filter(Word.study_count > 0).count()
    for model in (ReviewLog, ReviewCard, QuizResult, QuizSession, DailyLearning):
        db.execute(delete(model))
    db.execute(update(Word).values(status="unlearned", proficiency=0.0, study_count=0, correct_count=0, wrong_count=0,
                                   streak=0, last_studied_at=None))
    db.execute(update(Song).values(last_studied_at=None))
    db.flush()
    return {"reset_words": n, "pre_reset_backup": pre["name"]}
