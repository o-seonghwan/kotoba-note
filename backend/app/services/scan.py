"""AI 사진 스캔: 이미지 검증 → Gemini 추출 → 형태소 보정 → 중복 검사 → 검토용 결과.

분석 결과는 DB 단어장에 자동 저장하지 않는다. 사용자가 검토 화면에서 고른 항목만 commit 으로 저장한다.
"""
from __future__ import annotations

import hashlib
import io
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import errors as ai_errors
from app.ai import service as ai
from app.ai.prompts import SCAN_PROMPT, SCAN_SYSTEM
from app.ai.provider import ImageInput
from app.ai.scan_schema import PROMPT_VERSION, ScanResult, ScanWord
from app.config import BACKEND_DIR
from app.models import ScanHistory, Source, Word
from app.nlp import morph
from app.nlp.normalize import has_kanji, is_kana_only, kata_to_hira, normalize_reading, normalize_term
from app.nlp.pos import normalize_pos
from app.schemas.words import ExampleIn, MeaningIn, WordCreate
from app.services import words as word_svc
from app.services.duplicate import Candidate, find_duplicates

log = logging.getLogger("kotoba.scan")

ALLOWED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
MAX_SIDE = 2048
Image.MAX_IMAGE_PIXELS = 50_000_000  # 압축 폭탄 방지
LOW_CONFIDENCE = 0.7


class ImageValidationError(ValueError):
    pass


@dataclass
class PreparedImage:
    data: bytes
    mime_type: str
    width: int
    height: int
    sha256: str


def prepare_image(raw: bytes, max_bytes: int) -> PreparedImage:
    """형식·크기 검증 후 회전 보정·축소·재인코딩(EXIF 위치정보 등 메타데이터 제거)."""
    if not raw:
        raise ImageValidationError("빈 파일입니다.")
    if len(raw) > max_bytes:
        raise ImageValidationError(f"파일이 너무 큽니다. {max_bytes // (1024 * 1024)}MB 이하 이미지를 올려 주세요.")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ImageValidationError("JPG, PNG, WEBP 이미지만 올릴 수 있습니다.")
        img = Image.open(io.BytesIO(raw))
        img.load()
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ImageValidationError("이미지 파일을 읽을 수 없습니다. JPG, PNG, WEBP 형식인지 확인해 주세요.") from exc

    img = ImageOps.exif_transpose(img)
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P") and fmt == "PNG":
        img.save(out, format="PNG", optimize=True)
        mime = "image/png"
    else:
        img.convert("RGB").save(out, format="JPEG", quality=90)
        mime = "image/jpeg"
    data = out.getvalue()
    return PreparedImage(data, mime, img.width, img.height, hashlib.sha256(data).hexdigest())


# ───────────────────────── 결과 가공 ─────────────────────────

def build_item(w: ScanWord) -> dict:
    """AI 추출 결과 + 규칙 기반 보정 → 검토 항목. 필드마다 출처(image/ai/rule)를 기록한다."""
    from_img = set(w.from_image)
    origins: dict[str, str] = {"surface": "image"}
    notes: list[str] = []
    surface = w.surface.strip()

    rule = morph.analyze_word(surface)
    if rule and rule.conjugated:
        lemma, origins["lemma"] = rule.lemma, "rule"
        if w.lemma and normalize_term(w.lemma) != normalize_term(rule.lemma):
            notes.append(f"AI 기본형({w.lemma})과 형태소 분석 결과({rule.lemma})가 달라 형태소 분석 결과를 사용했습니다.")
    elif w.lemma and normalize_term(w.lemma) != normalize_term(surface):
        lemma, origins["lemma"] = w.lemma.strip(), "ai"
        rule = morph.analyze_word(lemma) or rule
    else:
        lemma = surface
    lemma_rule = morph.analyze_word(lemma) if lemma != surface else rule

    # 읽기
    rule_reading = lemma_rule.reading if lemma_rule and lemma_rule.reading else None
    if w.reading_hiragana:
        hiragana = kata_to_hira(normalize_term(w.reading_hiragana))
        origins["hiragana"] = "image" if "reading" in from_img else "ai"
        if rule_reading and has_kanji(lemma) and normalize_reading(rule_reading) != hiragana and origins["hiragana"] == "ai":
            notes.append(f"읽기를 확인해 주세요. (AI: {hiragana} / 사전: {rule_reading})")
    elif is_kana_only(lemma):
        hiragana, origins["hiragana"] = kata_to_hira(normalize_term(lemma)), "rule"
    elif rule_reading:
        hiragana, origins["hiragana"] = rule_reading, "rule"
    else:
        hiragana = None

    # 품사·동사 그룹
    pos = normalize_pos(w.pos) if w.pos else ""
    if pos:
        origins["pos"] = "image" if "pos" in from_img else "ai"
    elif lemma_rule and lemma_rule.pos not in ("other", "symbol"):
        pos, origins["pos"] = lemma_rule.pos, "rule"
    verb_group = lemma_rule.verb_group if lemma_rule and pos == "verb" else None
    if verb_group:
        origins["verb_group"] = "rule"
    adjective_type = {"i_adj": "i", "na_adj": "na"}.get(pos)
    if w.jlpt_estimate:
        origins["jlpt_level"] = "ai"

    meaning_origin = "image" if "meaning" in from_img else "ai"
    # 예문: 이미지에 실제로 있던 것만 사용 (AI가 만든 예문을 이미지 예문으로 저장하지 않음)
    example = w.example_sentence.strip() if w.example_sentence and "example" in from_img else None
    if w.example_sentence and not example:
        notes.append("이미지에서 확인되지 않은 예문은 제외했습니다.")
    translation = ((w.example_translation or "").strip() or None) if example else None

    needs_review = w.needs_review or w.confidence < LOW_CONFIDENCE or bool(
        [n for n in notes if n.startswith("읽기를 확인")])
    reasons = [r for r in [w.review_reason] if r] + ([f"인식 신뢰도 낮음 ({round(w.confidence * 100)}%)"] if w.confidence < LOW_CONFIDENCE else [])

    return {
        "client_id": uuid.uuid4().hex[:12],
        "surface": surface,
        "lemma": lemma,
        "kanji": (w.kanji or (lemma if has_kanji(lemma) else None)),
        "hiragana": hiragana,
        "pos": pos,
        "verb_group": verb_group,
        "adjective_type": adjective_type,
        "jlpt_level": w.jlpt_estimate,
        "meanings": [{"meaning": m, "origin": meaning_origin} for m in w.meanings_ko],
        "example_sentence": example,
        "example_translation": translation,
        "example_origin": "image" if example else None,
        "translation_origin": ("image" if "example_translation" in from_img else "ai") if translation else None,
        "conjugated_form": surface if normalize_term(surface) != normalize_term(lemma) else None,
        "confidence": round(w.confidence, 2),
        "needs_review": needs_review,
        "review_reasons": reasons + notes,
        "field_origins": origins,
    }


def duplicate_info(db: Session, item: dict) -> dict:
    matches = find_duplicates(db, Candidate(
        surface=item["surface"], lemma=item.get("lemma"), hiragana=item.get("hiragana"), pos=item.get("pos"),
        meanings=[m["meaning"] if isinstance(m, dict) else m for m in item.get("meanings", [])]))
    out = [{
        "word_id": m.word.id, "surface": m.word.surface, "lemma": m.word.lemma, "hiragana": m.word.hiragana,
        "pos": m.word.pos or "", "meanings": [x.meaning for x in m.word.meanings], "match_type": m.match_type,
        "score": m.score, "reason": m.reason, "suggested_action": m.suggested_action,
    } for m in matches]
    strong = next((m for m in out if m["match_type"] in ("same_word", "kana_variant")), None)
    return {
        "duplicates": out,
        "suggested_action": strong["suggested_action"] if strong else "new",
        "target_word_id": strong["word_id"] if strong else None,
    }


def _dedupe(items: list[dict]) -> list[dict]:
    seen: dict[tuple[str, str], dict] = {}
    for it in items:
        key = (normalize_term(it["lemma"]), it.get("hiragana") or "")
        if key in seen:
            prev = seen[key]
            have = {m["meaning"] for m in prev["meanings"]}
            prev["meanings"] += [m for m in it["meanings"] if m["meaning"] not in have]
            continue
        seen[key] = it
    return list(seen.values())


# ───────────────────────── 분석 ─────────────────────────

def analyze_image(db: Session, image: PreparedImage, file_name: str, store_image: bool) -> dict:
    provider_model = ai.get_provider().model
    history = db.scalar(select(ScanHistory).where(ScanHistory.image_hash == image.sha256, ScanHistory.model == provider_model))
    if not history:
        history = ScanHistory(file_name=file_name[:300], image_hash=image.sha256, model=provider_model)
        db.add(history)
        db.flush()
    try:
        result, cached = ai.generate(
            db, task="scan_image", system=SCAN_SYSTEM, prompt=SCAN_PROMPT, response_model=ScanResult,
            images=[ImageInput(image.data, image.mime_type)], cache_payload=f"{PROMPT_VERSION}:{image.sha256}",
        )
    except ai_errors.AIError as exc:
        history.status, history.error = "failed", type(exc).__name__
        db.commit()
        raise

    if store_image and not history.stored_image_path:
        folder = BACKEND_DIR / "uploads" / "scans"
        folder.mkdir(parents=True, exist_ok=True)
        ext = "png" if image.mime_type == "image/png" else "jpg"
        path = folder / f"{image.sha256}.{ext}"
        path.write_bytes(image.data)
        history.stored_image_path = str(path.relative_to(BACKEND_DIR))

    items = _dedupe([build_item(w) for w in result.words])
    for it in items:
        it.update(duplicate_info(db, it))
    history.status = "analyzed" if history.status != "committed" else history.status
    history.error = None
    history.extracted_count = len(items)
    db.commit()
    return {
        "scan_id": history.id, "file_name": file_name, "model": provider_model, "cached": cached,
        "is_vocabulary_image": result.is_vocabulary_image, "image_note": result.image_note,
        "image_stored": bool(history.stored_image_path), "items": items,
    }


# ───────────────────────── 저장 ─────────────────────────

def _scan_source(db: Session, scan_id: int | None, cache: dict) -> Source:
    if scan_id in cache:
        return cache[scan_id]
    history = db.get(ScanHistory, scan_id) if scan_id else None
    src = db.get(Source, history.source_id) if history and history.source_id else None
    if not src:
        title = f"사진 스캔 · {history.file_name}" if history else f"사진 스캔 · {datetime.now():%Y-%m-%d}"
        src = Source(kind="image", title=title[:300], detail=f"{datetime.now():%Y-%m-%d %H:%M}")
        db.add(src)
        db.flush()
        if history:
            history.source_id = src.id
    cache[scan_id] = src
    return src


def commit_items(db: Session, items: list) -> list[dict]:
    """검토를 마친 항목을 저장한다. 항목마다 savepoint 를 써서 하나가 실패해도 나머지는 저장된다."""
    results: list[dict] = []
    sources: dict = {}
    saved_per_scan: dict[int, int] = {}
    for it in items:
        res = {"client_id": it.client_id, "action": it.action, "status": "skipped", "word_id": None, "message": None}
        if it.action == "skip":
            res["message"] = "저장 제외"
            results.append(res)
            continue
        # 단어장에는 사전 기본형을 대표 표기로 저장하고, 이미지의 활용형은 출처 문맥(word_sources.context)으로 남긴다
        base = (it.lemma or it.surface).strip()
        data = WordCreate(
            surface=base, lemma=base, kanji=it.kanji, hiragana=it.hiragana, pos=it.pos,
            jlpt_level=it.jlpt_level, verb_group=it.verb_group, adjective_type=it.adjective_type,
            meanings=[MeaningIn(meaning=m.meaning, origin=m.origin) for m in it.meanings if m.meaning.strip()],
            examples=[ExampleIn(sentence=it.example_sentence, translation=it.example_translation, kind="source",
                                origin=it.example_origin or "user")] if it.example_sentence else [],
            field_origins=it.field_origins, force_separate=it.action == "save_separate",
        )
        try:
            with db.begin_nested():
                source = _scan_source(db, it.scan_id, sources)
                context = it.conjugated_form or (it.surface if it.surface.strip() != base else None)
                if it.action in ("new", "save_separate"):
                    word = word_svc.create_word(db, data, source=source, source_context=context)
                    res.update(status="created", word_id=word.id)
                else:
                    if not it.target_word_id or not db.get(Word, it.target_word_id):
                        raise word_svc.NotFoundError("합칠 기존 단어를 찾을 수 없습니다.")
                    word = word_svc.get_word(db, it.target_word_id, full=True)
                    r = word_svc.merge_into(db, word, data, it.action, source=source, source_context=context,
                                            overwrite_user_edits=it.overwrite_user_edits)
                    res.update(status="merged", word_id=word.id, detail=r)
            if it.scan_id:
                saved_per_scan[it.scan_id] = saved_per_scan.get(it.scan_id, 0) + 1
        except word_svc.DuplicateWordError as e:
            res.update(status="duplicate", message="이미 같은 단어가 있습니다. 처리 방식을 골라 주세요.",
                       duplicates=[{"word_id": m.word.id, "surface": m.word.surface, "match_type": m.match_type,
                                    "suggested_action": m.suggested_action} for m in e.matches])
        except (word_svc.NotFoundError, ValueError) as e:
            res.update(status="error", message=str(e))
        results.append(res)
    for scan_id, n in saved_per_scan.items():
        h = db.get(ScanHistory, scan_id)
        if h:
            h.saved_count += n
            h.status = "committed"
    db.commit()
    return results
