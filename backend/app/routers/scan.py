"""AI 사진 스캔 API."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import service as ai
from app.config import get_settings
from app.database import get_db
from app.models import ScanHistory
from app.schemas.words import JLPT, Origin
from app.services import scan as svc
from app.services import settings_store

router = APIRouter(prefix="/api/scan", tags=["scan"])


@router.post("/analyze")
async def analyze(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """이미지 1장을 분석해 검토용 결과를 돌려준다 (DB 단어장에는 저장하지 않음)."""
    if not ai.ai_available():
        raise HTTPException(503, detail="AI 기능이 꺼져 있어 사진 분석을 할 수 없습니다. backend/.env 에 GEMINI_API_KEY 를 설정해 주세요.")
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    try:
        image = svc.prepare_image(raw, max_bytes)
    except svc.ImageValidationError as e:
        raise HTTPException(422, detail=str(e))
    store = bool(settings_store.get(db, "store_scan_images"))
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(svc.analyze_image, db, image, file.filename or "image", store)


class MeaningItem(BaseModel):
    meaning: str = Field(max_length=300)
    origin: Origin = "user"


class CommitItem(BaseModel):
    client_id: str = Field(max_length=40)
    scan_id: int | None = None
    action: Literal["new", "keep_existing", "add_meaning", "update_existing", "add_source", "save_separate", "skip"]
    target_word_id: int | None = None
    overwrite_user_edits: bool = False
    surface: str = Field(min_length=1, max_length=100)
    lemma: str | None = Field(default=None, max_length=100)
    kanji: str | None = Field(default=None, max_length=100)
    hiragana: str | None = Field(default=None, max_length=200)
    pos: str | None = Field(default=None, max_length=30)
    jlpt_level: JLPT | None = None
    verb_group: Literal["godan", "ichidan", "irregular"] | None = None
    adjective_type: Literal["i", "na"] | None = None
    meanings: list[MeaningItem] = Field(default_factory=list, max_length=30)
    example_sentence: str | None = Field(default=None, max_length=1000)
    example_translation: str | None = Field(default=None, max_length=1000)
    example_origin: Origin | None = None
    conjugated_form: str | None = Field(default=None, max_length=100)
    field_origins: dict[str, Origin] = Field(default_factory=dict)


class CommitBody(BaseModel):
    items: list[CommitItem] = Field(min_length=1, max_length=500)


@router.post("/commit")
def commit(body: CommitBody, db: Session = Depends(get_db)):
    results = svc.commit_items(db, body.items)
    summary = {k: sum(1 for r in results if r["status"] == k) for k in ("created", "merged", "skipped", "duplicate", "error")}
    return {"results": results, "summary": summary}


class DupItem(BaseModel):
    client_id: str
    surface: str = Field(min_length=1, max_length=100)
    lemma: str | None = None
    hiragana: str | None = None
    pos: str | None = None
    meanings: list[str] = Field(default_factory=list)


@router.post("/check-duplicates")
def check_duplicates(items: list[DupItem], db: Session = Depends(get_db)):
    """검토 화면에서 사용자가 고친 항목의 중복을 다시 검사한다."""
    if len(items) > 500:
        raise HTTPException(422, detail="한 번에 500개까지 검사할 수 있습니다.")
    return [{"client_id": it.client_id, **svc.duplicate_info(db, it.model_dump())} for it in items]


@router.get("/history")
def history(db: Session = Depends(get_db)):
    rows = db.scalars(select(ScanHistory).order_by(ScanHistory.created_at.desc()).limit(50)).all()
    return [{"id": h.id, "file_name": h.file_name, "status": h.status, "extracted_count": h.extracted_count,
             "saved_count": h.saved_count, "model": h.model, "image_stored": bool(h.stored_image_path),
             "created_at": h.created_at} for h in rows]
