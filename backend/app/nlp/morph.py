"""SudachiPy 형태소 분석 — 기본형·읽기·품사·동사 그룹을 규칙 기반으로 구한다 (AI 불필요).

예) 食べました → 食べる / 行った → 行く / 美しかった → 美しい / 飲んでいる → 飲む
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache

from app.nlp.normalize import clean, kata_to_hira

_lock = threading.Lock()
_tokenizer = None


def _get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        with _lock:
            if _tokenizer is None:
                from sudachipy import Dictionary
                _tokenizer = Dictionary(dict="core").tokenizer()
    return _tokenizer


def available() -> bool:
    try:
        _get_tokenizer()
        return True
    except Exception:  # pragma: no cover - 사전 미설치 환경
        return False


@dataclass
class Token:
    surface: str
    lemma: str
    reading: str  # 히라가나 (표층형 읽기)
    pos: str  # 내부 품사 코드
    pos_detail: tuple[str, ...]
    conj_type: str  # 활용형 종류 (五段-カ行 ...)
    conj_form: str  # 활용형 (連用形-促音便 ...)
    normalized: str


_POS_MAP = {
    "動詞": "verb", "形容詞": "i_adj", "形状詞": "na_adj", "名詞": "noun", "代名詞": "pronoun",
    "副詞": "adverb", "助詞": "particle", "助動詞": "auxiliary", "接続詞": "conjunction",
    "感動詞": "interjection", "連体詞": "prenominal", "接頭辞": "prefix", "接尾辞": "suffix",
    "補助記号": "symbol", "記号": "symbol", "空白": "symbol",
}


def _map_pos(p: tuple[str, ...]) -> str:
    if p[0] == "名詞" and p[1] == "固有名詞":
        return "proper_noun"
    if p[0] == "名詞" and p[1] == "数詞":
        return "noun"
    return _POS_MAP.get(p[0], "other")


def verb_group_from_conj(conj_type: str) -> str | None:
    if conj_type.startswith("五段"):
        return "godan"
    if conj_type.startswith(("上一段", "下一段")):
        return "ichidan"
    if conj_type.startswith(("サ行変格", "カ行変格")):
        return "irregular"
    return None


def tokenize(text: str, mode: str = "C") -> list[Token]:
    from sudachipy import SplitMode
    sm = {"A": SplitMode.A, "B": SplitMode.B, "C": SplitMode.C}[mode]
    out: list[Token] = []
    for m in _get_tokenizer().tokenize(text, sm):
        p = tuple(m.part_of_speech())
        out.append(Token(
            surface=m.surface(), lemma=m.dictionary_form(), reading=kata_to_hira(m.reading_form()),
            pos=_map_pos(p), pos_detail=p, conj_type=p[4], conj_form=p[5], normalized=m.normalized_form(),
        ))
    return out


@lru_cache(maxsize=4096)
def reading_of(text: str) -> str:
    """단어 전체의 히라가나 읽기."""
    return "".join(t.reading for t in tokenize(text) if t.pos != "symbol")


# 동사/형용사 뒤에 붙어도 기본형 판정을 바꾸지 않는 요소 (활용 어미·보조 동사)
_TRAILING_POS = {"auxiliary", "particle", "suffix", "symbol"}
_AUX_VERBS = {"いる", "ある", "しまう", "おく", "くる", "いく", "みる", "くれる", "もらう", "あげる", "ない", "ほしい"}


@dataclass
class LemmaInfo:
    lemma: str
    reading: str | None
    pos: str
    verb_group: str | None
    adjective_type: str | None
    conjugated: bool  # 입력이 활용형이었는지
    source: str = "rule"


@lru_cache(maxsize=4096)
def analyze_word(text: str) -> LemmaInfo | None:
    """단어(또는 짧은 활용 구)를 사전 기본형으로 바꾼다. 해석할 수 없으면 None."""
    text = clean(text)
    if not text:
        return None
    try:
        toks = [t for t in tokenize(text) if t.pos != "symbol"]
    except Exception:  # pragma: no cover
        return None
    if not toks:
        return None
    head = toks[0]

    # 名詞(サ変) + する → 勉強する
    if len(toks) >= 2 and head.pos == "noun" and toks[1].lemma == "する" and "サ変可能" in head.pos_detail:
        rest_ok = all(t.pos in _TRAILING_POS or t.lemma in _AUX_VERBS for t in toks[2:])
        if rest_ok:
            lemma = head.surface + "する"
            return LemmaInfo(lemma, reading_of(lemma), "verb", "irregular", None, conjugated=toks[1].surface != "する" or len(toks) > 2)

    if head.pos in ("verb", "i_adj", "na_adj"):
        rest_ok = all(t.pos in _TRAILING_POS or (t.pos == "verb" and t.lemma in _AUX_VERBS) for t in toks[1:])
        if rest_ok:
            lemma = head.lemma
            vg = verb_group_from_conj(head.conj_type) if head.pos == "verb" else None
            adj = {"i_adj": "i", "na_adj": "na"}.get(head.pos)
            conjugated = lemma != text
            return LemmaInfo(lemma, reading_of(lemma), head.pos, vg, adj, conjugated)

    if len(toks) == 1:
        t = toks[0]
        return LemmaInfo(t.lemma if t.pos not in ("noun", "proper_noun") else t.surface, t.reading or None,
                         t.pos, None, None, conjugated=False)
    # 복합 명사·구: 표기를 그대로 둔다
    return LemmaInfo(text, reading_of(text) or None, toks[-1].pos if toks[-1].pos == "noun" else "expression",
                     None, None, conjugated=False)
