"""단어장 가져오기·내보내기 (CSV·JSON·Anki용 CSV). 모든 파일은 UTF-8로 쓴다.

- 가져오기는 2단계: 미리보기(검증·중복 검사, DB 변경 없음) → 확정(같은 파일을 다시 보내 저장).
- 중복은 기존 단어 검사 규칙(find_duplicates)을 그대로 써서 같은 단어를 두 번 만들지 않는다.
- 학습 기록(숙련도·복습 일정)은 단어장 파일로 옮기지 않는다 — 전체 백업으로 옮긴다.
- CSV 수식 삽입 방지: =, +, -, @ 로 시작하는 칸은 앞에 ' 를 붙여 내보내고, 가져올 때 다시 뗀다.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Source, Word, Wordbook, WordbookWord
from app.nlp.normalize import normalize_reading, normalize_term
from app.nlp.pos import POS_LABELS, normalize_pos
from app.schemas.words import ExampleIn, MeaningIn, RelationIn, WordCreate
from app.services import words as word_service
from app.services.duplicate import Candidate, find_duplicates

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
FORMAT_NAME = "kotoba-note.words"
STATUS_KO = {"unlearned": "미학습", "started": "학습 시작", "learning": "학습 중", "review_needed": "복습 필요",
             "mastered": "암기 완료"}

# (내부 키, 내보내기 헤더)
CSV_COLUMNS = [
    ("surface", "표기"), ("lemma", "기본형"), ("hiragana", "읽기"), ("meanings", "뜻"), ("pos", "품사"),
    ("jlpt_level", "JLPT(추정)"), ("examples", "예문"), ("example_translations", "예문 해석"),
    ("tags", "태그"), ("wordbooks", "단어장"), ("memo", "메모"), ("favorite", "즐겨찾기"),
    ("status", "숙련도"), ("created_at", "등록일"),
]
# 가져올 때 인식하는 헤더 이름 (소문자·공백 제거 후 비교)
HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "surface": ("표기", "단어", "일본어", "word", "surface", "expression", "front", "表記", "単語", "言葉"),
    "lemma": ("기본형", "사전형", "lemma", "dictionary", "辞書形", "基本形"),
    "hiragana": ("읽기", "읽는법", "후리가나", "발음", "reading", "hiragana", "kana", "furigana", "読み", "よみ", "ふりがな"),
    "katakana": ("가타카나", "katakana", "カタカナ"),
    "kanji": ("한자", "kanji", "漢字"),
    "meanings": ("뜻", "의미", "한국어", "한국어뜻", "meaning", "meanings", "back", "korean", "意味"),
    "pos": ("품사", "pos", "partofspeech", "品詞"),
    "jlpt_level": ("jlpt", "jlpt(추정)", "jlpt수준", "level", "레벨", "級"),
    "examples": ("예문", "example", "examples", "sentence", "例文"),
    "example_translations": ("예문해석", "해석", "예문번역", "translation", "exampletranslation", "訳"),
    "tags": ("태그", "tag", "tags", "タグ"),
    "wordbooks": ("단어장", "wordbook", "wordbooks", "deck"),
    "memo": ("메모", "memo", "note", "notes", "メモ"),
    "favorite": ("즐겨찾기", "favorite", "starred", "お気に入り"),
}
_ALIAS_LOOKUP = {a: k for k, aliases in HEADER_ALIASES.items() for a in aliases}
_POS_BY_LABEL = {v: k for k, v in POS_LABELS.items() if k}
_LIST_SPLIT = re.compile(r"\s*[;；\n]\s*")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
TRUE_WORDS = {"1", "true", "yes", "y", "o", "예", "★", "☆", "v", "✓"}


class ImportError_(Exception):
    """파일 전체를 읽을 수 없을 때 (화면에 그대로 보여 줄 한국어 메시지)."""


# ───────────────────────── 내보내기 ─────────────────────────

def export_words(db: Session, wordbook_id: int | None = None) -> list[Word]:
    stmt = select(Word).order_by(Word.created_at, Word.id).options(
        selectinload(Word.meanings), selectinload(Word.readings), selectinload(Word.examples),
        selectinload(Word.relations), selectinload(Word.tags), selectinload(Word.sources))
    if wordbook_id:
        if not db.get(Wordbook, wordbook_id):
            raise word_service.NotFoundError("단어장을 찾을 수 없습니다.")
        stmt = stmt.where(Word.id.in_(select(WordbookWord.word_id).where(WordbookWord.wordbook_id == wordbook_id)))
    return list(db.scalars(stmt).all())


def _wordbook_names(db: Session, word_ids: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    if not word_ids:
        return out
    rows = db.execute(select(WordbookWord.word_id, Wordbook.name).join(Wordbook, Wordbook.id == WordbookWord.wordbook_id)
                      .where(WordbookWord.word_id.in_(word_ids), Wordbook.kind == "custom")
                      .order_by(Wordbook.name)).all()
    for wid, name in rows:
        out.setdefault(wid, []).append(name)
    return out


def _safe_cell(v: str) -> str:
    return "'" + v if v and v.startswith(_FORMULA_START) else v


def to_csv(db: Session, words: list[Word]) -> bytes:
    books = _wordbook_names(db, [w.id for w in words])
    buf = io.StringIO()
    wr = csv.writer(buf, lineterminator="\r\n")
    wr.writerow([label for _, label in CSV_COLUMNS])
    for w in words:
        row = {
            "surface": w.surface, "lemma": w.lemma if w.lemma != w.surface else "", "hiragana": w.hiragana or "",
            "meanings": "; ".join(m.meaning for m in w.meanings), "pos": POS_LABELS.get(w.pos or "", w.pos or ""),
            "jlpt_level": w.jlpt_level or "",
            "examples": "\n".join(e.sentence for e in w.examples),
            "example_translations": "\n".join(e.translation or "" for e in w.examples) if any(e.translation for e in w.examples) else "",
            "tags": "; ".join(t.name for t in w.tags), "wordbooks": "; ".join(books.get(w.id, [])),
            "memo": w.memo or "", "favorite": "1" if w.favorite else "",
            "status": STATUS_KO.get(w.status, w.status), "created_at": w.created_at.strftime("%Y-%m-%d") if w.created_at else "",
        }
        wr.writerow([_safe_cell(row[k]) for k, _ in CSV_COLUMNS])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM: Excel에서 한글·일본어가 깨지지 않게


def to_json(db: Session, words: list[Word], wordbook_name: str | None = None) -> bytes:
    books = _wordbook_names(db, [w.id for w in words])
    items = []
    for w in words:
        items.append({
            "surface": w.surface, "lemma": w.lemma, "kanji": w.kanji, "hiragana": w.hiragana, "katakana": w.katakana,
            "readings": [r.reading for r in w.readings], "pos": w.pos or "", "jlpt_level": w.jlpt_level,
            "verb_group": w.verb_group, "adjective_type": w.adjective_type,
            "meanings": [{"meaning": m.meaning, "note": m.note} for m in w.meanings],
            "examples": [{"sentence": e.sentence, "translation": e.translation, "kind": e.kind} for e in w.examples],
            "relations": [{"relation_type": r.relation_type, "target_text": r.target_text, "note": r.note} for r in w.relations],
            "tags": [t.name for t in w.tags], "wordbooks": books.get(w.id, []),
            "memo": w.memo, "favorite": bool(w.favorite),
            "sources": [{"kind": s.kind, "title": s.title} for s in w.sources],
            "learning": {"status": w.status, "proficiency": round(w.proficiency or 0, 1), "study_count": w.study_count,
                         "correct_count": w.correct_count, "wrong_count": w.wrong_count},
            "created_at": w.created_at.isoformat() if w.created_at else None,
        })
    doc = {"format": FORMAT_NAME, "version": 1, "exported_at": datetime.now().isoformat(timespec="seconds"),
           "wordbook": wordbook_name, "count": len(items),
           "note": "learning 항목은 참고용이며 가져오기 때 반영하지 않습니다. 학습 기록은 전체 백업으로 옮기세요.",
           "words": items}
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


def _anki_tag(t: str) -> str:
    return re.sub(r"\s+", "_", t.strip())


def to_anki(words: list[Word]) -> bytes:
    """Anki '파일 가져오기'용 CSV. 열: 표기, 읽기, 뜻, 예문(해석), 태그. HTML 특수문자는 이스케이프한다."""
    buf = io.StringIO()
    buf.write("#separator:Comma\n#html:true\n#columns:Front,Reading,Meaning,Example,Tags\n#tags column:5\n")
    wr = csv.writer(buf, lineterminator="\n")
    for w in words:
        examples = "<br>".join(html.escape(e.sentence) + (f"<br><small>{html.escape(e.translation)}</small>" if e.translation else "")
                               for e in w.examples[:3])
        tags = [_anki_tag(t.name) for t in w.tags]
        if w.jlpt_level:
            tags.append(f"JLPT_{w.jlpt_level}_추정")
        tags.append("kotoba-note")
        wr.writerow([html.escape(w.surface), html.escape(w.hiragana or ""),
                     html.escape("; ".join(m.meaning for m in w.meanings)), examples, " ".join(tags)])
    return buf.getvalue().encode("utf-8")


# ───────────────────────── 가져오기: 파일 읽기 ─────────────────────────

@dataclass
class ParsedRow:
    line: int                 # 파일 안의 위치(사람이 보는 행 번호)
    data: WordCreate | None
    wordbooks: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class ParsedFile:
    format: str
    encoding: str
    rows: list[ParsedRow]
    columns: list[str] = field(default_factory=list)  # 인식한 열(내부 키)
    ignored_columns: list[str] = field(default_factory=list)


def _decode(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8-sig"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        # 한국어 Windows Excel의 'CSV' 저장 기본 인코딩
        return raw.decode("cp949"), "CP949(EUC-KR)"
    except UnicodeDecodeError as e:
        raise ImportError_("파일 인코딩을 읽을 수 없습니다. UTF-8로 저장한 파일을 올려 주세요.") from e


def _unsafe_cell(v: str) -> str:
    v = (v or "").strip()
    if len(v) > 1 and v[0] == "'" and v[1] in "=+-@":
        v = v[1:]
    return v


def _from_html(v: str) -> str:
    v = re.sub(r"<br\s*/?>", "\n", v, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", v))


def _split(v: str | None) -> list[str]:
    return [x for x in (_LIST_SPLIT.split(v.strip()) if v else []) if x]


def _pos(v: str | None) -> str | None:
    if not v:
        return None
    v = v.strip()
    return _POS_BY_LABEL.get(v) or normalize_pos(v)


def _build(rec: dict, line: int) -> ParsedRow:
    """한 행(dict) → WordCreate. 값의 출처는 모두 'import'로 기록한다."""
    surface = (rec.get("surface") or "").strip()
    if not surface:
        return ParsedRow(line, None, error="일본어 표기(표기 열)가 비어 있습니다.")
    meanings = rec.get("meanings") or []
    if isinstance(meanings, str):
        meanings = _split(meanings)
    m_in = []
    for m in meanings:
        if isinstance(m, dict):
            if (m.get("meaning") or "").strip():
                m_in.append(MeaningIn(meaning=m["meaning"][:300], note=(m.get("note") or None) and str(m["note"])[:300], origin="import"))
        elif str(m).strip():
            m_in.append(MeaningIn(meaning=str(m)[:300], origin="import"))
    examples = rec.get("examples") or []
    if isinstance(examples, str):
        sents = [x for x in examples.split("\n") if x.strip()]
        trans = (rec.get("example_translations") or "").split("\n")
        examples = [{"sentence": s, "translation": trans[i] if i < len(trans) else None} for i, s in enumerate(sents)]
    ex_in = [ExampleIn(sentence=str(e["sentence"]).strip()[:1000], translation=((e.get("translation") or "").strip() or None),
                       kind=e.get("kind") if e.get("kind") in ("basic", "daily", "source") else "basic", origin="import")
             for e in examples if isinstance(e, dict) and str(e.get("sentence") or "").strip()][:20]
    rel_in = []
    for r in rec.get("relations") or []:
        if isinstance(r, dict) and r.get("relation_type") in ("synonym", "antonym", "related", "collocation") and r.get("target_text"):
            rel_in.append(RelationIn(relation_type=r["relation_type"], target_text=str(r["target_text"])[:200],
                                     note=r.get("note"), origin="import"))
    tags = rec.get("tags") or []
    tags = _split(tags) if isinstance(tags, str) else [str(t) for t in tags]
    books = rec.get("wordbooks") or []
    books = _split(books) if isinstance(books, str) else [str(b) for b in books]
    fav = rec.get("favorite")
    favorite = fav if isinstance(fav, bool) else (str(fav).strip().lower() in TRUE_WORDS if fav else False)
    readings = [r for r in (rec.get("readings") or []) if isinstance(r, str)]
    hira = rec.get("hiragana") or None
    payload = {
        "surface": surface, "lemma": rec.get("lemma") or None, "kanji": rec.get("kanji") or None,
        "hiragana": hira, "katakana": rec.get("katakana") or None, "pos": _pos(rec.get("pos")),
        "jlpt_level": rec.get("jlpt_level") or None, "memo": rec.get("memo") or None, "favorite": favorite,
        "verb_group": rec.get("verb_group") or None, "adjective_type": rec.get("adjective_type") or None,
        "meanings": m_in[:30], "examples": ex_in, "relations": rel_in[:50], "tags": tags[:30],
        "extra_readings": [r for r in readings if r != hira][:10],
    }
    payload["field_origins"] = {k: "import" for k in ("surface", "lemma", "kanji", "hiragana", "katakana", "pos", "jlpt_level")
                                if payload.get(k)}
    try:
        data = WordCreate(**payload)
    except ValidationError as e:
        return ParsedRow(line, None, error=_error_ko(e.errors()[0]))
    return ParsedRow(line, data, wordbooks=[b[:100] for b in books][:10])


_FIELD_KO = {"surface": "표기", "lemma": "기본형", "kanji": "한자", "hiragana": "읽기", "katakana": "가타카나", "pos": "품사",
             "jlpt_level": "JLPT", "memo": "메모", "meanings": "뜻", "examples": "예문", "tags": "태그", "relations": "관련어",
             "verb_group": "동사 그룹", "adjective_type": "형용사 종류", "meaning": "뜻", "sentence": "예문", "translation": "예문 해석"}


def _error_ko(err: dict) -> str:
    loc = [str(x) for x in err.get("loc", []) if not str(x).isdigit()]
    field = _FIELD_KO.get(loc[-1], loc[-1]) if loc else "값"
    kind, ctx = err.get("type", ""), err.get("ctx") or {}
    if loc and loc[-1] == "jlpt_level":
        return "JLPT 값은 N5·N4·N3·N2·N1 중 하나(또는 비움)여야 합니다."
    if kind == "literal_error":
        return f"{field}: 허용되지 않는 값입니다 (가능한 값: {ctx.get('expected', '')})."
    if kind in ("string_too_long", "too_long"):
        return f"{field}: 너무 깁니다 (최대 {ctx.get('max_length', '')})."
    if kind in ("string_too_short", "missing"):
        return f"{field}: 비어 있습니다."
    return f"{field}: 값이 올바르지 않습니다."


def parse(raw: bytes, filename: str) -> ParsedFile:
    if not raw:
        raise ImportError_("빈 파일입니다.")
    if len(raw) > MAX_FILE_BYTES:
        raise ImportError_(f"파일이 너무 큽니다. {MAX_FILE_BYTES // 1024 // 1024}MB 이하로 나눠서 올려 주세요.")
    text, enc = _decode(raw)
    name = (filename or "").lower()
    if name.endswith(".json") or text.lstrip().startswith(("{", "[")):
        return _parse_json(text, enc)
    return _parse_csv(text, enc)


def _parse_json(text: str, enc: str) -> ParsedFile:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise ImportError_(f"JSON 형식이 올바르지 않습니다 ({e.lineno}번째 줄).") from e
    items = doc.get("words") if isinstance(doc, dict) else doc
    if not isinstance(items, list):
        raise ImportError_("JSON에서 단어 목록을 찾지 못했습니다. {\"words\": [...]} 또는 [...] 형식이어야 합니다.")
    if len(items) > MAX_ROWS:
        raise ImportError_(f"한 번에 {MAX_ROWS}개까지 가져올 수 있습니다. (파일: {len(items)}개)")
    rows = []
    for i, it in enumerate(items, start=1):
        if not isinstance(it, dict):
            rows.append(ParsedRow(i, None, error="단어 항목이 객체({...})가 아닙니다."))
            continue
        rec = {k: v for k, v in it.items() if k != "learning"}  # 학습 상태는 가져오지 않는다
        rows.append(_build(rec, i))
    return ParsedFile("json", enc, rows, columns=["JSON"])


def _parse_csv(text: str, enc: str) -> ParsedFile:
    lines = text.splitlines(keepends=True)
    meta = {ln[1:].split(":", 1)[0].strip().lower(): ln.split(":", 1)[1].strip()
            for ln in lines[:10] if ln.startswith("#") and ":" in ln}
    body = "".join(ln for ln in lines if not ln.startswith("#"))  # Anki 머리줄(#separator: 등) 건너뜀
    anki_html = meta.get("html", "").lower() == "true"
    if meta.get("columns"):  # Anki 파일은 열 이름이 '#columns:' 줄에 있다
        sep = {"comma": ",", "tab": "\t", "semicolon": ";"}.get(meta.get("separator", "").lower(), ",")
        body = meta["columns"].replace(",", sep) + "\n" + body
    sample = body[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delim = dialect.delimiter
    except csv.Error:
        delim = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(body), delimiter=delim)
    try:
        header = next(reader)
    except StopIteration as e:
        raise ImportError_("CSV에 내용이 없습니다.") from e
    keys: list[str | None] = []
    for h in header:
        k = re.sub(r"\s+", "", (h or "").strip().lower())
        keys.append(_ALIAS_LOOKUP.get(k))
    if "surface" not in keys:
        raise ImportError_("첫 줄(헤더)에서 '표기' 열을 찾지 못했습니다. 첫 줄에 표기·읽기·뜻 같은 열 이름을 넣어 주세요. "
                           "(인식하는 이름 예: 표기/단어/word, 읽기/reading, 뜻/meaning, 품사, JLPT, 예문, 태그, 단어장, 메모)")
    rows: list[ParsedRow] = []
    for n, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise ImportError_(f"한 번에 {MAX_ROWS}행까지 가져올 수 있습니다. 파일을 나눠서 올려 주세요.")
        rec: dict = {}
        for k, v in zip(keys, cells):
            if anki_html and v:
                v = _from_html(v)
            if k and v and k not in rec:
                rec[k] = _unsafe_cell(v) if k not in ("examples", "example_translations") else v.strip().lstrip("'")
        if anki_html and isinstance(rec.get("tags"), str):
            rec["tags"] = "; ".join(t for t in rec["tags"].split() if t != "kotoba-note" and not t.startswith("JLPT_"))
        rows.append(_build(rec, n))
    return ParsedFile("csv", enc, rows, columns=[k for k in dict.fromkeys(keys) if k],
                      ignored_columns=[h for h, k in zip(header, keys) if not k and h.strip()])


# ───────────────────────── 가져오기: 미리보기·저장 ─────────────────────────

def _identity(d: WordCreate) -> tuple[str, str, str]:
    lemma = d.lemma or d.surface
    reading = normalize_reading(d.hiragana) if d.hiragana else ""
    return normalize_term(lemma), reading, normalize_pos(d.pos)


def _classify(db: Session, pf: ParsedFile) -> list[dict]:
    seen: dict[tuple, int] = {}
    out = []
    for r in pf.rows:
        item = {"line": r.line, "surface": None, "hiragana": None, "meanings": [], "status": "invalid",
                "message": r.error, "existing_id": None, "existing_surface": None, "wordbooks": r.wordbooks}
        if r.data:
            d = r.data
            item.update(surface=d.surface, hiragana=d.hiragana, meanings=[m.meaning for m in d.meanings])
            key = _identity(d)
            if key in seen:
                item.update(status="in_file", message=f"파일의 {seen[key]}행과 같은 단어 — 뜻·예문을 합칩니다.")
            else:
                seen[key] = r.line
                matches = find_duplicates(db, Candidate(surface=d.surface, lemma=d.lemma or d.surface, hiragana=d.hiragana,
                                                        pos=d.pos, meanings=[m.meaning for m in d.meanings]))
                strong = [m for m in matches if m.match_type in ("same_word", "kana_variant")]
                if strong:
                    m = strong[0]
                    item.update(status="duplicate", existing_id=m.word.id, existing_surface=m.word.surface, message=m.reason)
                else:
                    item.update(status="new", message=matches[0].reason if matches else None)
        out.append(item)
    return out


def preview(db: Session, raw: bytes, filename: str) -> dict:
    pf = parse(raw, filename)
    items = _classify(db, pf)
    counts = {k: sum(1 for x in items if x["status"] == k) for k in ("new", "duplicate", "in_file", "invalid")}
    return {"format": pf.format, "encoding": pf.encoding, "columns": pf.columns, "ignored_columns": pf.ignored_columns,
            "total": len(items), "counts": counts, "items": items[:500], "truncated": len(items) > 500}


def _get_or_create_wordbook(db: Session, name: str) -> Wordbook:
    name = name.strip()[:100]
    wb = db.scalar(select(Wordbook).where(Wordbook.name == name))
    if not wb:
        wb = Wordbook(name=name, kind="custom")
        db.add(wb)
        db.flush()
    return wb


def _link_wordbook(db: Session, wb: Wordbook, word_id: int) -> None:
    if not db.get(WordbookWord, (wb.id, word_id)):
        db.add(WordbookWord(wordbook_id=wb.id, word_id=word_id))


def commit(db: Session, raw: bytes, filename: str, *, duplicate_action: str = "merge",
           wordbook_id: int | None = None, new_wordbook_name: str | None = None, use_file_wordbooks: bool = True) -> dict:
    """미리보기와 같은 규칙으로 저장한다. duplicate_action: merge(뜻·예문·태그만 추가, 기존 값은 바꾸지 않음) / skip."""
    pf = parse(raw, filename)
    target: Wordbook | None = None
    if wordbook_id:
        target = db.get(Wordbook, wordbook_id)
        if not target:
            raise word_service.NotFoundError("단어장을 찾을 수 없습니다.")
    elif new_wordbook_name and new_wordbook_name.strip():
        target = _get_or_create_wordbook(db, new_wordbook_name)

    source = Source(kind="import", title=f"가져오기: {filename[:200] or '파일'}",
                    detail=f"{pf.format.upper()} · {datetime.now():%Y-%m-%d %H:%M}")
    db.add(source)
    db.flush()

    by_key: dict[tuple, int] = {}
    result = {"created": 0, "merged": 0, "skipped": 0, "invalid": 0, "errors": [], "source_id": source.id,
              "wordbook_id": target.id if target else None}
    for r in pf.rows:
        if not r.data:
            result["invalid"] += 1
            result["errors"].append({"line": r.line, "message": r.error})
            continue
        d = r.data
        key = _identity(d)
        word: Word | None = None
        try:
            if key in by_key:  # 파일 안의 중복 → 앞 행에서 만든/찾은 단어에 합친다
                word = word_service.get_word(db, by_key[key])
                word_service.merge_into(db, word, d, "add_meaning", source=source)
                result["merged"] += 1
            else:
                matches = find_duplicates(db, Candidate(surface=d.surface, lemma=d.lemma or d.surface, hiragana=d.hiragana,
                                                        pos=d.pos, meanings=[m.meaning for m in d.meanings]))
                strong = [m for m in matches if m.match_type in ("same_word", "kana_variant")]
                if strong:
                    word = word_service.get_word(db, strong[0].word.id)
                    if duplicate_action == "skip":
                        result["skipped"] += 1
                        by_key[key] = word.id
                        continue
                    word_service.merge_into(db, word, d, "add_meaning", source=source)
                    result["merged"] += 1
                else:
                    word = word_service.create_word(db, d, source=source)
                    result["created"] += 1
                by_key[key] = word.id
        except word_service.DuplicateWordError:
            result["skipped"] += 1
            continue
        if target:
            _link_wordbook(db, target, word.id)
        if use_file_wordbooks:
            for name in r.wordbooks:
                wb = _get_or_create_wordbook(db, name)
                if wb.kind == "custom":
                    _link_wordbook(db, wb, word.id)
        db.flush()
    result["errors"] = result["errors"][:200]
    if not (result["created"] or result["merged"]):
        db.delete(source)  # 아무것도 저장하지 않았으면 빈 출처를 남기지 않는다
        result["source_id"] = None
    db.flush()
    return result
