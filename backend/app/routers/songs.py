"""노래 학습 API: 노래 검색·등록, 가사 입력(붙여넣기/TXT/이미지 OCR), 가사 어휘 분석, 저장, 노래별 단어장."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai import service as ai
from app.ai.provider import ImageInput
from app.config import get_settings
from app.database import get_db
from app.lyrics import lyrics_input as li
from app.lyrics.song_search import SongSearchError, search_songs
from app.models import Song, Wordbook
from app.nlp import morph
from app.schemas.words import JLPT, Origin
from app.services import scan as scan_svc
from app.services import songs as svc

router = APIRouter(tags=["songs"])
TXT_MAX_BYTES = 200_000


# ───── 노래 검색·등록 ─────

@router.get("/api/songs/search")
def search(q: str, limit: int = 20):
    if not q.strip():
        raise HTTPException(422, detail="검색어를 입력해 주세요.")
    try:
        results = search_songs(q, limit=max(1, min(limit, 50)))
    except SongSearchError as e:
        raise HTTPException(503, detail=e.message)
    return [r.to_dict() for r in results]


class SongIn(BaseModel):
    external_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    artist: str = Field(default="", max_length=300)
    album: str | None = Field(default=None, max_length=300)
    release_date: str | None = Field(default=None, max_length=30)
    artwork_url: str | None = Field(default=None, max_length=500)
    service_url: str | None = Field(default=None, max_length=500)


def _safe_url(u: str | None) -> str | None:
    return u if u and u.startswith("https://") else None


@router.post("/api/songs")
def create_song(body: SongIn, db: Session = Depends(get_db)):
    if body.external_id:
        existing = db.scalar(select(Song).where(Song.external_id == body.external_id))
        if existing:
            return {**svc.song_out(existing, svc.song_progress(db, [existing.id])[existing.id]), "already_exists": True}
    song = Song(external_id=body.external_id, title=body.title.strip(), artist=body.artist.strip(),
                album=body.album, release_date=body.release_date, artwork_url=_safe_url(body.artwork_url),
                service_url=_safe_url(body.service_url), analysis_summary={})
    db.add(song)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="이미 등록된 노래입니다.")
    db.refresh(song)
    return {**svc.song_out(song), "already_exists": False}


@router.get("/api/songs")
def list_songs(db: Session = Depends(get_db)):
    songs = db.scalars(select(Song).order_by(Song.created_at.desc(), Song.id.desc())).all()
    prog = svc.song_progress(db, [s.id for s in songs])
    return [svc.song_out(s, prog[s.id]) for s in songs]


def _get_song(db: Session, song_id: int) -> Song:
    song = db.get(Song, song_id)
    if not song:
        raise HTTPException(404, detail="노래를 찾을 수 없습니다.")
    return song


@router.get("/api/songs/{song_id}")
def get_song(song_id: int, db: Session = Depends(get_db)):
    song = _get_song(db, song_id)
    words = svc.song_words(db, song)
    wb = db.scalar(select(Wordbook).where(Wordbook.song_id == song.id))
    out = svc.song_out(song, svc.song_progress(db, [song.id])[song.id])
    return {**out, "wordbook_id": wb.id if wb else None, "words": words,
            "wrong_count": sum(1 for w in words if w["wrong_count"] > 0)}


@router.delete("/api/songs/{song_id}")
def delete_song(song_id: int, db: Session = Depends(get_db)):
    """노래와 노래 단어장 연결만 지운다. 단어 자체와 단어의 출처 기록은 남긴다."""
    song = _get_song(db, song_id)
    db.delete(song)
    db.commit()
    return {"deleted": song_id}


# ───── 가사 입력 ─────

@router.post("/api/lyrics/from-txt")
async def lyrics_from_txt(file: UploadFile = File(...)):
    raw = await file.read(TXT_MAX_BYTES + 1)
    try:
        text = li.decode_txt(raw, max_bytes=TXT_MAX_BYTES)
    except li.LyricsError as e:
        raise HTTPException(422, detail=str(e))
    return {"text": text, "chars": len(text), "lines": text.count("\n") + 1}


@router.post("/api/lyrics/from-image")
async def lyrics_from_image(file: UploadFile = File(...)):
    """가사 이미지 → 텍스트(OCR). 결과는 사용자가 확인·수정한 뒤 분석한다. 이미지와 OCR 결과는 저장·캐시하지 않는다."""
    if not ai.ai_available():
        raise HTTPException(503, detail="AI 기능이 꺼져 있어 가사 이미지를 읽을 수 없습니다. 가사를 붙여넣거나 TXT 파일을 올려 주세요.")
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    try:
        image = scan_svc.prepare_image(raw, max_bytes)
    except scan_svc.ImageValidationError as e:
        raise HTTPException(422, detail=str(e))

    def run():
        result, _ = ai.generate(None, task="lyrics_ocr", system=li.OCR_SYSTEM, prompt=li.OCR_PROMPT,
                                response_model=li.LyricsOCR, images=[ImageInput(image.data, image.mime_type)],
                                use_cache=False)
        return result

    result = await run_in_threadpool(run)
    if not result.has_japanese_text or not result.lines:
        raise HTTPException(422, detail="이미지에서 일본어 가사를 찾지 못했습니다. 가사가 잘 보이도록 잘라서 다시 올려 주세요.")
    try:
        text = li.clean_lyrics("\n".join(result.lines))
    except li.LyricsError as e:
        raise HTTPException(422, detail=str(e))
    return {"text": text, "chars": len(text), "lines": text.count("\n") + 1}


# ───── 분석·저장 ─────

class AnalyzeBody(BaseModel):
    text: str = Field(max_length=li.MAX_LYRICS_CHARS * 2)
    include_particles: bool = False
    include_auxiliaries: bool = False
    include_interjections: bool = False
    include_proper_nouns: bool = True
    use_ai: bool = False


@router.post("/api/songs/{song_id}/analyze")
def analyze(song_id: int, body: AnalyzeBody, db: Session = Depends(get_db)):
    """가사 어휘 분석. 결과만 돌려주고 단어장·가사는 저장하지 않는다."""
    _get_song(db, song_id)
    if not morph.available():
        raise HTTPException(503, detail="형태소 분석 사전을 불러오지 못했습니다. scripts\\setup.bat 로 패키지를 다시 설치해 주세요.")
    try:
        text = li.clean_lyrics(body.text)
    except li.LyricsError as e:
        raise HTTPException(422, detail=str(e))
    opts = svc.AnalyzeOptions(body.include_particles, body.include_auxiliaries,
                              body.include_interjections, body.include_proper_nouns)
    return svc.analyze_lyrics(db, text, opts, body.use_ai)


class SaveMeaning(BaseModel):
    meaning: str = Field(max_length=300)
    origin: Origin = "user"


class SaveItem(BaseModel):
    key: str = Field(max_length=40)
    action: Literal["new", "link", "skip"]
    word_id: int | None = None
    lemma: str = Field(min_length=1, max_length=100)
    kanji: str | None = Field(default=None, max_length=100)
    hiragana: str | None = Field(default=None, max_length=200)
    hiragana_origin: Origin | None = None
    pos: str | None = Field(default=None, max_length=30)
    verb_group: Literal["godan", "ichidan", "irregular"] | None = None
    adjective_type: Literal["i", "na"] | None = None
    jlpt_level: JLPT | None = None
    jlpt_origin: str | None = Field(default=None, max_length=10)
    meanings: list[SaveMeaning] = Field(default_factory=list, max_length=10)
    context_meaning: str | None = Field(default=None, max_length=300)
    occurrences: int = Field(default=1, ge=1, le=10000)
    surface_forms: list[str] = Field(default_factory=list, max_length=10)
    importance: int = Field(default=1, ge=1, le=3)


class SaveBody(BaseModel):
    items: list[SaveItem] = Field(min_length=1, max_length=2000)
    summary: dict | None = None
    lyrics_source: Literal["paste", "txt", "image"] | None = None


@router.post("/api/songs/{song_id}/save")
def save(song_id: int, body: SaveBody, db: Session = Depends(get_db)):
    song = _get_song(db, song_id)
    for it in body.items:
        it.surface_forms = [f.strip()[:100] for f in it.surface_forms if f.strip()]
    results = svc.save_words(db, song, body.items, body.summary, body.lyrics_source)
    summary = {k: sum(1 for r in results if r["status"] == k) for k in ("created", "linked", "skipped", "error")}
    wb = svc.song_wordbook(db, song)
    db.commit()
    return {"results": results, "summary": summary, "wordbook_id": wb.id}
