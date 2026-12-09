"""단어장 CRUD·검색·필터·일괄 작업 API."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Tag, Wordbook, WordbookWord, WordTag
from app.schemas.words import (
    BulkAction, DuplicateCandidate, DuplicateMatch, DuplicateResult, WordCreate, WordOut, WordPage, WordUpdate,
)
from app.services import words as svc
from app.services.duplicate import Candidate, find_duplicates, is_duplicate
from app.services.serialize import word_list_item, word_out

router = APIRouter(prefix="/api/words", tags=["words"])

SortKey = Literal["recent", "gojuon", "proficiency", "proficiency_asc", "accuracy", "accuracy_asc", "wrong", "due"]


def _match_out(m) -> DuplicateMatch:
    w = m.word
    return DuplicateMatch(word_id=w.id, surface=w.surface, lemma=w.lemma, hiragana=w.hiragana, pos=w.pos or "",
                          meanings=[x.meaning for x in w.meanings], match_type=m.match_type, score=m.score,
                          reason=m.reason, suggested_action=m.suggested_action)


def _wordbook_ids(db: Session, word_id: int) -> list[int]:
    return list(db.scalars(select(WordbookWord.wordbook_id).where(WordbookWord.word_id == word_id)).all())


def _out(db: Session, word_id: int):
    from app.models import WordSource
    ctx = {sid: c for sid, c in db.execute(select(WordSource.source_id, WordSource.context)
                                            .where(WordSource.word_id == word_id, WordSource.context.is_not(None)))}
    return word_out(svc.get_word(db, word_id, full=True), _wordbook_ids(db, word_id), ctx)


@router.get("", response_model=WordPage)
def list_words(
    db: Session = Depends(get_db),
    q: str | None = Query(None, max_length=100),
    search_in: Literal["all", "japanese", "reading", "meaning", "lemma"] = "all",
    jlpt: list[str] = Query(default=[]),
    pos: list[str] = Query(default=[]),
    tag_id: list[int] = Query(default=[]),
    status: list[str] = Query(default=[]),
    source_id: int | None = None,
    source_kind: str | None = Query(None, max_length=20),
    favorite: bool | None = None,
    due: bool = False,
    wordbook_id: int | None = None,
    song_id: int | None = None,
    sort: SortKey = "recent",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    from app.services.mastery import refresh_overdue
    if refresh_overdue(db):  # 복습 예정일이 지난 단어를 '복습 필요'로 표시
        db.commit()
    rows, total = svc.list_words(
        db, q=q, search_in=search_in, jlpt=jlpt or None, pos=pos or None, tag_ids=tag_id or None,
        status=status or None, source_id=source_id, source_kind=source_kind, favorite=favorite, due_only=due,
        wordbook_id=wordbook_id, song_id=song_id, sort=sort, page=page, page_size=page_size,
    )
    return WordPage(items=[word_list_item(w) for w in rows], total=total, page=page, page_size=page_size)


@router.get("/ids", response_model=list[int])
def list_word_ids(
    db: Session = Depends(get_db),
    q: str | None = Query(None, max_length=100),
    search_in: Literal["all", "japanese", "reading", "meaning", "lemma"] = "all",
    jlpt: list[str] = Query(default=[]), pos: list[str] = Query(default=[]),
    tag_id: list[int] = Query(default=[]), status: list[str] = Query(default=[]),
    source_kind: str | None = None, favorite: bool | None = None, due: bool = False,
):
    """현재 필터에 해당하는 전체 ID (전체 선택용)."""
    return svc.list_words(db, q=q, search_in=search_in, jlpt=jlpt or None, pos=pos or None,
                          tag_ids=tag_id or None, status=status or None, source_kind=source_kind,
                          favorite=favorite, due_only=due, ids_only=True)


@router.post("/check-duplicates", response_model=DuplicateResult)
def check_duplicates(body: DuplicateCandidate, db: Session = Depends(get_db)):
    matches = find_duplicates(db, Candidate(surface=body.surface, lemma=body.lemma, hiragana=body.hiragana,
                                            pos=body.pos, meanings=body.meanings))
    return DuplicateResult(is_duplicate=is_duplicate(matches), matches=[_match_out(m) for m in matches])


@router.post("", response_model=WordOut, status_code=201)
def create_word(body: WordCreate, db: Session = Depends(get_db)):
    try:
        word = svc.create_word(db, body)
        db.commit()
    except svc.DuplicateWordError as e:
        db.rollback()
        raise HTTPException(409, detail={
            "message": "이미 비슷한 단어가 있습니다. 기존 단어에 뜻을 추가하거나 '별도 단어로 저장'을 선택하세요.",
            "matches": [_match_out(m).model_dump() for m in e.matches],
        })
    return _out(db, word.id)


@router.get("/{word_id}", response_model=WordOut)
def get_word(word_id: int, db: Session = Depends(get_db)):
    return _out(db, word_id)


@router.patch("/{word_id}", response_model=WordOut)
def update_word(word_id: int, body: WordUpdate, db: Session = Depends(get_db)):
    word = svc.get_word(db, word_id, full=True)
    try:
        svc.update_word(db, word, body)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, detail=str(e))
    db.commit()
    return _out(db, word_id)


@router.delete("/{word_id}", status_code=204)
def delete_word(word_id: int, db: Session = Depends(get_db)):
    svc.get_word(db, word_id)
    svc.delete_words(db, [word_id])
    db.commit()


class MergeBody(BaseModel):
    action: Literal["keep_existing", "add_meaning", "update_existing", "add_source"]
    word: WordCreate
    overwrite_user_edits: bool = False


@router.post("/{word_id}/merge")
def merge_word(word_id: int, body: MergeBody, db: Session = Depends(get_db)):
    """중복 단어 처리: 새로 입력한 정보를 기존 단어에 합친다."""
    word = svc.get_word(db, word_id, full=True)
    result = svc.merge_into(db, word, body.word, body.action, overwrite_user_edits=body.overwrite_user_edits)
    db.commit()
    return {**result, "word": _out(db, word_id)}


@router.post("/bulk")
def bulk_action(body: BulkAction, db: Session = Depends(get_db)):
    from app.models import Word
    requested = list(dict.fromkeys(body.word_ids))
    # 내 단어만 남긴다(다른 사용자의 단어 id 는 조회 범위 밖이라 걸러진다)
    own = set(db.scalars(select(Word.id).where(Word.id.in_(requested))))
    ids = [i for i in requested if i in own]
    affected = 0
    if body.action == "delete":
        affected = svc.delete_words(db, ids)
    elif body.action in ("set_favorite", "unset_favorite"):
        from sqlalchemy import update
        from app.models import Word
        affected = db.execute(update(Word).where(Word.id.in_(ids)).values(favorite=body.action == "set_favorite")).rowcount
    elif body.action in ("add_tags", "remove_tags"):
        if not body.tags:
            raise HTTPException(422, detail="태그를 하나 이상 입력해 주세요.")
        for name in body.tags:
            if body.action == "add_tags":
                tag = svc.get_or_create_tag(db, name)
                existing = set(db.scalars(select(WordTag.word_id).where(WordTag.tag_id == tag.id, WordTag.word_id.in_(ids))))
                for wid in ids:
                    if wid not in existing:
                        db.add(WordTag(word_id=wid, tag_id=tag.id))
                        affected += 1
            else:
                tag = db.scalar(select(Tag).where(Tag.name == name.strip()))
                if tag:
                    from sqlalchemy import delete
                    affected += db.execute(delete(WordTag).where(WordTag.tag_id == tag.id, WordTag.word_id.in_(ids))).rowcount
    elif body.action in ("add_to_wordbook", "remove_from_wordbook"):
        if not body.wordbook_id or not db.get(Wordbook, body.wordbook_id):
            raise HTTPException(404, detail="단어장을 찾을 수 없습니다.")
        if body.action == "add_to_wordbook":
            existing = set(db.scalars(select(WordbookWord.word_id).where(
                WordbookWord.wordbook_id == body.wordbook_id, WordbookWord.word_id.in_(ids))))
            for wid in ids:
                if wid not in existing:
                    db.add(WordbookWord(wordbook_id=body.wordbook_id, word_id=wid))
                    affected += 1
        else:
            from sqlalchemy import delete
            affected = db.execute(delete(WordbookWord).where(
                WordbookWord.wordbook_id == body.wordbook_id, WordbookWord.word_id.in_(ids))).rowcount
    db.commit()
    return {"affected": affected}
