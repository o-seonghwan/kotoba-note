"""학습 관리 API: 홈 대시보드, 학습 통계, 가져오기·내보내기, 백업·복구, 초기화. AI를 쓰지 않는다."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.accounts import require_admin
from app.database import get_db
from app.models import Wordbook
from app.services import backup, dashboard, mastery, stats, transfer

router = APIRouter(prefix="/api", tags=["manage"])
ADMIN = Depends(require_admin)  # 전체 DB 백업·복구는 관리자만


class ConfirmBody(BaseModel):
    confirm: str = Field(default="", max_length=50)


def _download(content: bytes, filename: str, media: str) -> Response:
    ascii_name = re.sub(r"[-_]{2,}", "-", filename.encode("ascii", "ignore").decode()) or "export"
    return Response(content=content, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store"})


# ───────────────────────── 대시보드·통계 ─────────────────────────

@router.get("/dashboard")
def home(db: Session = Depends(get_db)):
    if mastery.refresh_overdue(db):
        db.commit()
    return dashboard.home(db)


@router.get("/stats")
def overview(db: Session = Depends(get_db), days: int = Query(30, ge=0, le=3650),
             group: Literal["day", "week", "month"] = "day"):
    """days=0 이면 전체 기간."""
    return stats.overview(db, days=days or None, group=group)


@router.get("/stats/calendar")
def calendar(db: Session = Depends(get_db)):
    return stats.calendar(db)


# ───────────────────────── 내보내기·가져오기 ─────────────────────────

@router.get("/export/words")
def export_words(db: Session = Depends(get_db), format: Literal["csv", "json", "anki"] = "csv",
                 wordbook_id: int | None = None):
    words = transfer.export_words(db, wordbook_id)
    wb_name = db.get(Wordbook, wordbook_id).name if wordbook_id else None
    stamp = datetime.now().strftime("%Y%m%d")
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", wb_name or "전체")[:40]
    base = f"kotoba-{safe}-{stamp}"
    if format == "json":
        return _download(transfer.to_json(db, words, wb_name), f"{base}.json", "application/json; charset=utf-8")
    if format == "anki":
        return _download(transfer.to_anki(words), f"{base}-anki.csv", "text/csv; charset=utf-8")
    return _download(transfer.to_csv(db, words), f"{base}.csv", "text/csv; charset=utf-8")


async def _read(file: UploadFile, limit: int) -> bytes:
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(413, detail=f"파일이 너무 큽니다(최대 {limit // 1024 // 1024}MB).")
    return raw


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = await _read(file, transfer.MAX_FILE_BYTES)
    try:
        return transfer.preview(db, raw, file.filename or "")
    except transfer.ImportError_ as e:
        raise HTTPException(400, detail=str(e))


@router.post("/import/commit")
async def import_commit(file: UploadFile = File(...), duplicate_action: Literal["merge", "skip"] = Form("merge"),
                        wordbook_id: int | None = Form(None), new_wordbook_name: str | None = Form(None, max_length=100),
                        use_file_wordbooks: bool = Form(True), db: Session = Depends(get_db)):
    raw = await _read(file, transfer.MAX_FILE_BYTES)
    try:
        result = transfer.commit(db, raw, file.filename or "", duplicate_action=duplicate_action, wordbook_id=wordbook_id,
                                 new_wordbook_name=new_wordbook_name, use_file_wordbooks=use_file_wordbooks)
    except transfer.ImportError_ as e:
        db.rollback()
        raise HTTPException(400, detail=str(e))
    db.commit()
    return result


# ───────────────────────── 백업·복구 ─────────────────────────

def _backup_error(e: Exception) -> HTTPException:
    if isinstance(e, FileNotFoundError):
        return HTTPException(404, detail="백업 파일을 찾을 수 없습니다.")
    return HTTPException(400, detail=str(e))


@router.get("/backups", dependencies=[ADMIN])
def list_backups(db: Session = Depends(get_db)):
    try:
        path = backup.db_file(db.get_bind())
        supported = True
    except backup.BackupError:
        path, supported = None, False
    return {"supported": supported, "items": backup.list_backups() if supported else [],
            "db_size": path.stat().st_size if path and path.exists() else None,
            "folder": "backend/backups" if not get_settings().backup_dir.strip() else "서버 영구 디스크"}


@router.post("/backups", status_code=201, dependencies=[ADMIN])
def create_backup(db: Session = Depends(get_db)):
    try:
        return backup.create_backup(db.get_bind(), "manual")
    except backup.BackupError as e:
        raise _backup_error(e)


@router.get("/backups/{name}", dependencies=[ADMIN])
def download_backup(name: str):
    try:
        p = backup.backup_path(name)
    except (backup.BackupError, FileNotFoundError) as e:
        raise _backup_error(e)
    return FileResponse(p, media_type="application/octet-stream", filename=name, headers={"Cache-Control": "no-store"})


@router.delete("/backups/{name}", status_code=204, dependencies=[ADMIN])
def delete_backup(name: str):
    try:
        backup.delete_backup(name)
    except (backup.BackupError, FileNotFoundError) as e:
        raise _backup_error(e)


def _require(body: ConfirmBody, phrase: str) -> None:
    if body.confirm.strip() != phrase:
        raise HTTPException(400, detail=f"확인 문구 ‘{phrase}’를 정확히 입력해야 진행합니다.")


@router.post("/backups/{name}/restore", dependencies=[ADMIN])
def restore_backup(name: str, body: ConfirmBody, db: Session = Depends(get_db)):
    _require(body, backup.CONFIRM_RESTORE)
    engine = db.get_bind()
    db.close()  # 이 요청의 연결도 닫고 덮어쓴다
    try:
        return backup.restore(engine, backup.backup_path(name))
    except (backup.BackupError, FileNotFoundError) as e:
        raise _backup_error(e)


@router.post("/backups/upload", dependencies=[ADMIN])
async def upload_backup(file: UploadFile = File(...), restore_now: bool = Form(False), confirm: str = Form(""),
                        db: Session = Depends(get_db)):
    """백업 파일 올리기(검사 후 backups 폴더에 보관). restore_now=true 이면 바로 복구한다."""
    raw = await _read(file, backup.MAX_UPLOAD_BYTES)
    try:
        backup.db_file(db.get_bind())
        if restore_now:
            _require(ConfirmBody(confirm=confirm), backup.CONFIRM_RESTORE)
        saved = backup.save_upload(raw)
        if not restore_now:
            return {"saved": saved.name, **backup.inspect_file(saved)}
        engine = db.get_bind()
        db.close()
        return {"saved": saved.name, **backup.restore(engine, saved)}
    except backup.BackupError as e:
        raise _backup_error(e)


# ───────────────────────── 초기화 ─────────────────────────

@router.post("/reset/words")
def reset_words(body: ConfirmBody, db: Session = Depends(get_db)):
    _require(body, backup.CONFIRM_RESET_WORDS)
    try:
        out = backup.reset_words(db)
    except backup.BackupError as e:
        db.rollback()
        raise _backup_error(e)
    db.commit()
    return out


@router.post("/reset/learning")
def reset_learning(body: ConfirmBody, db: Session = Depends(get_db)):
    _require(body, backup.CONFIRM_RESET_LEARNING)
    try:
        out = backup.reset_learning(db)
    except backup.BackupError as e:
        db.rollback()
        raise _backup_error(e)
    db.commit()
    return out
