"""노래 가사 어휘 분석·저장.

흐름: 사용자가 제공한 가사 → 형태소 분석(SudachiPy) → 사용 형태 묶기·기본형·등장 횟수
      → 단어장과 비교(5가지 상태) → (선택) AI 뜻·문맥 의미 보완 → 사용자가 고른 단어 저장.

- 가사 원문은 DB에 저장하지 않는다. 분석 요청 동안 메모리에서만 쓰고 버린다.
- 저장하는 것: 노래 정보, 추출 어휘(단어 행), song_words(등장 횟수·사용 형태·문맥 의미·중요도), 통계 요약.
- 노래마다 단어를 새로 만들지 않는다: 이미 있는 단어는 연결만 한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai import errors as ai_errors
from app.ai import service as ai
from app.ai.prompts import SONG_PROMPT, SONG_SYSTEM
from app.ai.song_schema import BATCH_SIZE, PROMPT_VERSION, SongEnrichment
from app.models import Song, SongWord, Source, Word, Wordbook, WordbookWord
from app.nlp import morph
from app.nlp.normalize import has_kanji, kata_to_hira, normalize_term
from app.schemas.words import MeaningIn, WordCreate
from app.services import words as word_svc
from app.services.duplicate import Candidate, find_duplicates

log = logging.getLogger("kotoba.songs")

# 단어장 비교 상태 (화면에서 색+아이콘+텍스트로 표시)
SONG_STATUSES = ("new", "registered", "learning", "review_needed", "mastered")
_WORD_STATUS_MAP = {
    "unlearned": "registered", "started": "learning", "learning": "learning",
    "review_needed": "review_needed", "mastered": "mastered",
}

CONTENT_POS = {"noun", "verb", "i_adj", "na_adj", "adverb", "pronoun", "conjunction", "prenominal"}
_CHAIN_PARTICLES = {"て", "で", "ば", "ちゃ", "じゃ", "たら", "ちゃっ", "じゃっ"}
_JP_CHAR = __import__("re").compile(r"[぀-ヿ一-鿿々]")
MAX_ENTRIES_FOR_AI = 400


@dataclass
class AnalyzeOptions:
    include_particles: bool = False
    include_auxiliaries: bool = False
    include_interjections: bool = False
    include_proper_nouns: bool = True


@dataclass
class Entry:
    lemma: str
    hiragana: str | None
    pos: str
    verb_group: str | None = None
    adjective_type: str | None = None
    occurrences: int = 0
    surface_forms: list[str] = field(default_factory=list)
    context: str | None = None  # 처음 등장한 가사 줄 (응답에만 포함, 저장하지 않음)
    first_index: int = 0


# ───────────────────────── 형태소 분석 → 어휘 목록 ─────────────────────────

def _is_aux_verb(t: morph.Token) -> bool:
    # 보조 동사(いる・しまう・なる…)와 보조 형용사(ない・ほしい…)
    return t.pos in ("verb", "i_adj") and "非自立可能" in t.pos_detail


def _chain_end(toks: list[morph.Token], i: int) -> int:
    """동사·형용사 head 뒤에 붙는 조동사·て·보조동사를 묶어 실제 사용 형태(会いたくて, 待っていた)의 끝을 구한다."""
    head = toks[i]
    j = i + 1
    while j < len(toks) and j - i < 8:
        t = toks[j]
        if t.pos == "auxiliary":
            # な형용사 + な/だ 는 묶되, 명사 뒤 だ 같은 것은 head 가 아니므로 여기 오지 않는다
            j += 1
        elif t.pos == "particle" and len(t.pos_detail) > 1 and t.pos_detail[1] == "接続助詞" and t.surface in _CHAIN_PARTICLES:
            j += 1
        elif _is_aux_verb(t) and (toks[j - 1].pos in ("auxiliary", "particle") or j - 1 == i):
            # 待って-いる, 泣いて-しまう, なければ-なら-ない, 美しく-ない
            j += 1
        else:
            break
    if head.pos == "na_adj":
        # 綺麗な / 綺麗だった 까지만
        j = min(j, i + 3)
    return j


def _keep(t: morph.Token, opts: AnalyzeOptions) -> bool:
    if t.pos == "symbol" or not _JP_CHAR.search(t.surface):
        return False
    if len(t.pos_detail) > 1 and t.pos_detail[1] == "数詞":
        return False
    if t.pos in CONTENT_POS:
        return True
    return {
        "particle": opts.include_particles,
        "auxiliary": opts.include_auxiliaries,
        "interjection": opts.include_interjections,
        "proper_noun": opts.include_proper_nouns,
    }.get(t.pos, False)


def extract_entries(text: str, opts: AnalyzeOptions) -> tuple[list[Entry], int]:
    """가사 → (어휘 목록, 집계에 포함된 전체 등장 수)."""
    entries: dict[tuple[str, str, str], Entry] = {}
    total = 0
    order = 0

    def add(lemma: str, reading: str | None, pos: str, form: str, line: str, vg=None, adj=None):
        nonlocal total, order
        key = (normalize_term(lemma), reading or "", pos)
        e = entries.get(key)
        if not e:
            e = Entry(lemma=lemma, hiragana=reading or None, pos=pos, verb_group=vg, adjective_type=adj,
                      context=line[:200], first_index=order)
            entries[key] = e
            order += 1
        e.occurrences += 1
        form = form.strip()
        if form and form not in e.surface_forms and len(e.surface_forms) < 10:
            e.surface_forms.append(form)
        total += 1

    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        toks = morph.tokenize(line)
        i = 0
        while i < len(toks):
            t = toks[i]
            # 名詞(サ変可能) + する → 勉強する
            if (t.pos == "noun" and "サ変可能" in t.pos_detail and i + 1 < len(toks) and toks[i + 1].lemma == "する"):
                end = _chain_end(toks, i + 1)
                form = "".join(x.surface for x in toks[i:end])
                lemma = t.surface + "する"
                add(lemma, morph.reading_of(lemma), "verb", form, line, vg="irregular")
                _emit_function_words(toks[i + 2:end], opts, add, line)
                i = end
                continue
            if t.pos in ("verb", "i_adj", "na_adj") and _keep(t, opts):
                end = _chain_end(toks, i)
                form = "".join(x.surface for x in toks[i:end])
                vg = morph.verb_group_from_conj(t.conj_type) if t.pos == "verb" else None
                adj = {"i_adj": "i", "na_adj": "na"}.get(t.pos)
                add(t.lemma, morph.reading_of(t.lemma) or t.reading, t.pos, form, line, vg=vg, adj=adj)
                _emit_function_words(toks[i + 1:end], opts, add, line)
                i = end
                continue
            if _keep(t, opts):
                lemma = t.lemma if t.pos not in ("noun", "proper_noun", "pronoun") else t.surface
                add(lemma, t.reading or None, t.pos, t.surface, line)
            i += 1
    out = sorted(entries.values(), key=lambda e: e.first_index)
    return out, total


def _emit_function_words(toks, opts: AnalyzeOptions, add, line: str) -> None:
    """사용 형태로 묶인 조사·조동사는 토글이 켜져 있을 때만 별도 어휘로 센다. 보조동사(いる 등)는 세지 않는다."""
    for t in toks:
        if t.pos in ("particle", "auxiliary") and _keep(t, opts):
            add(t.lemma, morph.reading_of(t.lemma) or None, t.pos, t.surface, line)


# ───────────────────────── 단어장 비교·중요도 ─────────────────────────

def match_existing(db: Session, e: Entry) -> Word | None:
    matches = find_duplicates(db, Candidate(surface=e.lemma, lemma=e.lemma, hiragana=e.hiragana, pos=e.pos))
    strong = next((m for m in matches if m.match_type == "same_word"), None) or \
        next((m for m in matches if m.match_type == "kana_variant"), None)
    return strong.word if strong else None


def song_status(word: Word | None) -> str:
    if word is None:
        return "new"
    return _WORD_STATUS_MAP.get(word.status, "registered")


def importance(occurrences: int, pos: str) -> int:
    """규칙 기반 중요도 1~3: 이 노래 안의 등장 횟수와 품사만 사용 (외부 빈도 데이터는 쓰지 않음)."""
    score = 1
    if occurrences >= 2:
        score += 1
    if occurrences >= 4:
        score += 1
    if pos not in CONTENT_POS and pos != "proper_noun":
        score -= 1
    return max(1, min(3, score))


# ───────────────────────── AI 보완 ─────────────────────────

def enrich_with_ai(db: Session, items: list[dict]) -> tuple[int, bool]:
    """뜻·문맥 의미·JLPT 추정을 채운다. (AI 호출 수, 모두 캐시였는지)를 돌려준다. 실패 시 AIError 를 그대로 올린다."""
    targets = items[:MAX_ENTRIES_FOR_AI]
    calls = 0
    all_cached = True
    for start in range(0, len(targets), BATCH_SIZE):
        batch = targets[start:start + BATCH_SIZE]
        payload = [{"id": i, "lemma": it["lemma"], "reading": it["hiragana"], "pos": it["pos"],
                    "form": it["surface_forms"][0] if it["surface_forms"] else it["lemma"], "line": it["context"] or ""}
                   for i, it in enumerate(batch)]
        body = json.dumps({"words": payload}, ensure_ascii=False)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        result, cached = ai.generate(
            db, task="song_words", system=SONG_SYSTEM, prompt=SONG_PROMPT + body,
            response_model=SongEnrichment, cache_payload=f"{PROMPT_VERSION}:{digest}",
        )
        calls += 0 if cached else 1
        all_cached = all_cached and cached
        by_id = {w.id: w for w in result.words}
        for i, it in enumerate(batch):
            info = by_id.get(i)
            if not info:
                continue
            if info.meanings_ko and not it["existing_meanings"]:
                it["meanings"] = [{"meaning": m, "origin": "ai"} for m in info.meanings_ko]
            it["context_meaning"] = info.context_meaning_ko
            if info.jlpt_estimate and not it["jlpt_level"]:
                it["jlpt_level"], it["jlpt_origin"] = info.jlpt_estimate, "ai"
    return calls, all_cached


# ───────────────────────── 분석 ─────────────────────────

def compute_stats(items: list[dict], total_tokens: int) -> dict:
    unique = len(items)
    by_status = {s: 0 for s in SONG_STATUSES}
    jlpt = {k: 0 for k in ("N5", "N4", "N3", "N2", "N1", "unknown")}
    for it in items:
        by_status[it["status"]] += 1
        jlpt[it["jlpt_level"] or "unknown"] += 1
    registered = unique - by_status["new"]
    top = sorted(items, key=lambda x: (-x["occurrences"], x["order"]))[:10]
    return {
        "total_tokens": total_tokens,
        "unique_words": unique,
        "registered": registered,
        "new": by_status["new"],
        "mastered": by_status["mastered"],
        "by_status": by_status,
        "registration_rate": round(registered / unique, 3) if unique else 0.0,
        "mastery_rate": round(by_status["mastered"] / unique, 3) if unique else 0.0,
        "top_words": [{"lemma": t["lemma"], "hiragana": t["hiragana"], "occurrences": t["occurrences"]} for t in top],
        "jlpt_distribution": jlpt,
    }


def analyze_lyrics(db: Session, text: str, opts: AnalyzeOptions, use_ai: bool) -> dict:
    entries, total = extract_entries(text, opts)
    items: list[dict] = []
    for idx, e in enumerate(entries):
        word = match_existing(db, e)
        existing_meanings = [m.meaning for m in word.meanings] if word else []
        items.append({
            "key": f"{idx}",
            "order": idx,
            "lemma": e.lemma,
            "kanji": e.lemma if has_kanji(e.lemma) else None,
            "hiragana": kata_to_hira(e.hiragana) if e.hiragana else None,
            "pos": e.pos,
            "verb_group": e.verb_group,
            "adjective_type": e.adjective_type,
            "occurrences": e.occurrences,
            "surface_forms": e.surface_forms,
            "context": e.context,
            "status": song_status(word),
            "word_id": word.id if word else None,
            "existing_surface": word.surface if word else None,
            "existing_meanings": existing_meanings,
            "wrong_count": word.wrong_count if word else 0,
            "meanings": [],
            "context_meaning": None,
            "jlpt_level": word.jlpt_level if word else None,
            "jlpt_origin": "word" if word and word.jlpt_level else None,
            "importance": importance(e.occurrences, e.pos),
        })

    ai_info = {"requested": use_ai, "used": False, "cached": False, "calls": 0, "error": None, "truncated": False}
    if use_ai and items:
        if not ai.ai_available():
            ai_info["error"] = "AI 기능이 꺼져 있어 뜻 자동 보완을 하지 못했습니다. 형태소 분석 결과만 표시합니다."
        else:
            try:
                calls, cached = enrich_with_ai(db, items)
                ai_info.update(used=True, calls=calls, cached=cached, truncated=len(items) > MAX_ENTRIES_FOR_AI)
                db.commit()
            except ai_errors.AIError as exc:
                db.rollback()
                ai_info["error"] = f"{exc.message} 형태소 분석 결과만 표시합니다."
    return {"items": items, "stats": compute_stats(items, total), "ai": ai_info,
            "options": opts.__dict__, "morph_available": True}


# ───────────────────────── 노래·저장 ─────────────────────────

def _song_source(db: Session, song: Song) -> Source:
    src = db.get(Source, song.source_id) if song.source_id else None
    if not src:
        title = f"노래 · {song.title}" + (f" — {song.artist}" if song.artist else "")
        src = Source(kind="song", title=title[:300], detail=song.service_url)
        db.add(src)
        db.flush()
        song.source_id = src.id
    return src


def song_wordbook(db: Session, song: Song) -> Wordbook:
    wb = db.scalar(select(Wordbook).where(Wordbook.song_id == song.id))
    if wb:
        return wb
    base = f"♪ {song.title}"[:90]
    name = base
    n = 2
    while db.scalar(select(Wordbook.id).where(Wordbook.name == name)):
        name = f"{base} ({song.artist or n})"[:100] if n == 2 else f"{base} ({n})"
        n += 1
    wb = Wordbook(name=name, kind="song", song_id=song.id, description=f"노래 '{song.title}'에서 모은 단어")
    db.add(wb)
    db.flush()
    return wb


def _upsert_song_word(db: Session, song: Song, word: Word, it) -> None:
    sw = db.get(SongWord, (song.id, word.id))
    if not sw:
        sw = SongWord(song_id=song.id, word_id=word.id)
        db.add(sw)
    sw.occurrences = it.occurrences
    sw.surface_forms = list(dict.fromkeys(it.surface_forms))[:10]
    if it.context_meaning:
        sw.context_meaning = it.context_meaning[:300]
    sw.importance = it.importance


def save_words(db: Session, song: Song, items: list, summary: dict | None, lyrics_source: str | None) -> list[dict]:
    """사용자가 고른 어휘를 저장한다. 새 단어는 만들고, 기존 단어는 연결만 한다(사용자 데이터 덮어쓰기 없음)."""
    src = _song_source(db, song)
    wb = song_wordbook(db, song)
    results: list[dict] = []
    for it in items:
        res = {"key": it.key, "status": "skipped", "word_id": None, "message": None}
        if it.action == "skip":
            results.append(res)
            continue
        context = ", ".join(f for f in it.surface_forms if f != it.lemma)[:500] or None
        try:
            with db.begin_nested():
                word = db.get(Word, it.word_id) if it.word_id else None
                if it.action == "link" and not word:
                    raise word_svc.NotFoundError("연결할 기존 단어를 찾을 수 없습니다.")
                if it.action == "new":
                    origins = {"lemma": "rule", "hiragana": it.hiragana_origin or "rule", "pos": "rule"}
                    if it.verb_group:
                        origins["verb_group"] = "rule"
                    if it.jlpt_level:
                        origins["jlpt_level"] = it.jlpt_origin if it.jlpt_origin in ("ai", "user") else "ai"
                    data = WordCreate(
                        surface=it.lemma, lemma=it.lemma, kanji=it.kanji, hiragana=it.hiragana, pos=it.pos,
                        jlpt_level=it.jlpt_level, verb_group=it.verb_group, adjective_type=it.adjective_type,
                        meanings=[MeaningIn(meaning=m.meaning, origin=m.origin) for m in it.meanings if m.meaning.strip()],
                        field_origins=origins,
                    )
                    try:
                        word = word_svc.create_word(db, data, source=src, source_context=context)
                        res["status"] = "created"
                    except word_svc.DuplicateWordError as e:
                        # 분석 후 같은 단어가 생겼으면 새로 만들지 않고 기존 단어에 연결
                        strong = next(m for m in e.matches if m.match_type in ("same_word", "kana_variant"))
                        word = strong.word
                        word_svc.link_source(db, word, src, context)
                        res["status"] = "linked"
                else:
                    word_svc.link_source(db, word, src, context)
                    res["status"] = "linked"
                if not db.get(WordbookWord, (wb.id, word.id)):
                    db.add(WordbookWord(wordbook_id=wb.id, word_id=word.id))
                _upsert_song_word(db, song, word, it)
                db.flush()
                res["word_id"] = word.id
        except (word_svc.NotFoundError, ValueError) as e:
            res.update(status="error", message=str(e))
        results.append(res)

    if summary is not None:
        song.analysis_summary = {
            "total_tokens": int(summary.get("total_tokens", 0)),
            "unique_words": int(summary.get("unique_words", 0)),
            "analyzed_at": datetime.now().isoformat(timespec="seconds"),
        }
    if lyrics_source:
        song.lyrics_source = lyrics_source
    db.commit()
    return results


# ───────────────────────── 조회 ─────────────────────────

def song_progress(db: Session, song_ids: list[int]) -> dict[int, dict]:
    if not song_ids:
        return {}
    rows = db.execute(
        select(SongWord.song_id, Word.status, func.count())
        .join(Word, Word.id == SongWord.word_id)
        .where(SongWord.song_id.in_(song_ids))
        .group_by(SongWord.song_id, Word.status)
    ).all()
    out: dict[int, dict] = {sid: {"word_count": 0, "mastered": 0, "learning": 0} for sid in song_ids}
    for sid, status, n in rows:
        o = out[sid]
        o["word_count"] += n
        if status == "mastered":
            o["mastered"] += n
        elif status in ("started", "learning", "review_needed"):
            o["learning"] += n
    for o in out.values():
        o["completion"] = round(o["mastered"] / o["word_count"], 3) if o["word_count"] else 0.0
    return out


def song_out(song: Song, progress: dict | None = None) -> dict:
    p = progress or {"word_count": 0, "mastered": 0, "learning": 0, "completion": 0.0}
    return {
        "id": song.id, "external_id": song.external_id, "title": song.title, "artist": song.artist,
        "album": song.album, "release_date": song.release_date, "artwork_url": song.artwork_url,
        "service_url": song.service_url, "lyrics_source": song.lyrics_source,
        "analysis_summary": song.analysis_summary or {}, "created_at": song.created_at,
        "last_studied_at": song.last_studied_at, **p,
    }


def song_words(db: Session, song: Song) -> list[dict]:
    from app.services.serialize import word_list_item
    rows = db.execute(
        select(SongWord, Word).join(Word, Word.id == SongWord.word_id).where(SongWord.song_id == song.id)
        .options(selectinload(Word.meanings), selectinload(Word.tags), selectinload(Word.sources),
                 selectinload(Word.review_card))
    ).all()
    out = []
    for sw, w in rows:
        item = word_list_item(w).model_dump(mode="json")
        item.update(song_status=song_status(w), occurrences=sw.occurrences, surface_forms=sw.surface_forms or [],
                    context_meaning=sw.context_meaning, importance=sw.importance)
        out.append(item)
    out.sort(key=lambda x: (-x["occurrences"], x["lemma"]))
    return out
