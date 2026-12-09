"""중복 단어 검사.

단순 문자열 일치가 아니라 기본형·한자 표기·읽기·품사·뜻을 종합해 판단한다.

match_type
- same_word          : 기본형·읽기·품사 계열이 모두 같음 → 같은 단어
- kana_variant       : 한쪽이 가나 표기이고 읽기가 같음 (たべる ↔ 食べる) → 같은 단어일 가능성 높음
- same_form_diff_pos : 표기·읽기는 같지만 품사 계열이 다름 → 별도 단어 권장
- diff_reading       : 표기는 같지만 읽기가 다름 (今日 きょう/こんにち) → 사용자 판단
- homophone          : 읽기만 같고 한자 표기가 다름 (会う/合う) → 별도 단어 (참고용 표시)
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Word
from app.nlp.normalize import is_kana_only, normalize_meaning, normalize_reading, normalize_term
from app.nlp.pos import normalize_pos, pos_family


@dataclass
class Candidate:
    surface: str
    lemma: str | None = None
    hiragana: str | None = None
    pos: str | None = None
    meanings: list[str] | None = None

    @property
    def lemma_norm(self) -> str:
        return normalize_term(self.lemma or self.surface)

    @property
    def reading_norm(self) -> str:
        if self.hiragana:
            return normalize_reading(self.hiragana)
        # 가나만으로 된 표기는 그 자체가 읽기
        base = self.lemma or self.surface
        return normalize_reading(base) if is_kana_only(base) else ""


@dataclass
class Match:
    word: Word
    match_type: str
    score: float
    reason: str
    suggested_action: str


def _meaning_overlap(a: list[str], b: list[str]) -> float:
    na = {normalize_meaning(x) for x in a if x}
    nb = {normalize_meaning(x) for x in b if x}
    na.discard("")
    nb.discard("")
    if not na or not nb:
        return 0.0
    # 부분 포함(예: '먹다' ⊂ '밥을 먹다')도 겹침으로 본다
    hits = sum(1 for x in na if any(x in y or y in x for y in nb))
    return hits / min(len(na), len(nb))


def find_duplicates(db: Session, cand: Candidate, exclude_id: int | None = None) -> list[Match]:
    lemma_n = cand.lemma_norm
    reading_n = cand.reading_norm
    surface_n = normalize_term(cand.surface)
    pos = normalize_pos(cand.pos)
    meanings = cand.meanings or []

    conds = [Word.lemma_norm == lemma_n, Word.lemma_norm == surface_n]
    if reading_n:
        conds += [Word.reading_norm == reading_n, Word.lemma_norm == reading_n]
    stmt = select(Word).where(or_(*conds)).options(selectinload(Word.meanings)).limit(50)
    rows = db.scalars(stmt).all()

    results: list[Match] = []
    for w in rows:
        if exclude_id and w.id == exclude_id:
            continue
        w_meanings = [m.meaning for m in w.meanings]
        overlap = _meaning_overlap(meanings, w_meanings)
        same_lemma = w.lemma_norm in (lemma_n, surface_n)
        same_reading = bool(reading_n and w.reading_norm and w.reading_norm == reading_n)
        reading_unknown = not reading_n or not w.reading_norm
        pos_known = bool(pos and w.pos)
        same_pos = (not pos_known) or pos_family(pos) == pos_family(w.pos)
        kana_side = is_kana_only(cand.lemma or cand.surface) != is_kana_only(w.lemma)

        if same_lemma and (same_reading or reading_unknown) and same_pos:
            score = 0.9 + 0.1 * overlap
            if reading_unknown:
                score -= 0.1
            results.append(Match(w, "same_word", round(score, 2),
                                 "기본형·읽기·품사가 같습니다." if not reading_unknown else "기본형·품사가 같습니다(읽기 정보 없음).",
                                 "add_meaning" if meanings and overlap < 1 else "add_source"))
        elif same_lemma and (same_reading or reading_unknown) and not same_pos:
            results.append(Match(w, "same_form_diff_pos", round(0.55 + 0.2 * overlap, 2),
                                 "표기·읽기는 같지만 품사가 다릅니다. 다른 단어일 수 있습니다.",
                                 "save_separate"))
        elif same_lemma and not same_reading:
            results.append(Match(w, "diff_reading", round(0.5 + 0.3 * overlap, 2),
                                 "표기는 같지만 읽는 법이 다릅니다. (예: 今日 きょう/こんにち)",
                                 "add_meaning" if overlap >= 0.5 else "save_separate"))
        elif same_reading and kana_side and same_pos:
            score = 0.7 + 0.25 * overlap
            results.append(Match(w, "kana_variant", round(score, 2),
                                 "한쪽이 가나 표기이고 읽기가 같습니다. 같은 단어인지 확인해 주세요.",
                                 "add_source" if overlap >= 0.5 else "keep_existing"))
        elif same_reading:
            results.append(Match(w, "homophone", round(0.2 + 0.2 * overlap, 2),
                                 "읽기만 같고 표기가 다릅니다(동음이의어). 보통 별도 단어입니다.",
                                 "save_separate"))
    results.sort(key=lambda m: m.score, reverse=True)
    return results


# 같은 단어로 볼 만큼 강한 일치
STRONG_TYPES = {"same_word", "kana_variant"}


def is_duplicate(matches: list[Match]) -> bool:
    return any(m.match_type in STRONG_TYPES or m.match_type in ("same_form_diff_pos", "diff_reading") for m in matches)
