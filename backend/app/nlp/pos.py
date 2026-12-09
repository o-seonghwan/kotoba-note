"""품사 체계. 내부 코드는 영어, 화면 표시는 한국어."""
from __future__ import annotations

POS_LABELS: dict[str, str] = {
    "noun": "명사",
    "verb": "동사",
    "i_adj": "い형용사",
    "na_adj": "な형용사",
    "adverb": "부사",
    "pronoun": "대명사",
    "particle": "조사",
    "auxiliary": "조동사",
    "conjunction": "접속사",
    "interjection": "감탄사",
    "prenominal": "연체사",
    "prefix": "접두사",
    "suffix": "접미사",
    "counter": "조수사",
    "proper_noun": "고유명사",
    "expression": "표현·관용구",
    "other": "기타",
    "": "미분류",
}

# 한국어/일본어 표기로 들어온 품사를 내부 코드로
_ALIASES: dict[str, str] = {
    "명사": "noun", "名詞": "noun",
    "동사": "verb", "動詞": "verb",
    "い형용사": "i_adj", "형용사": "i_adj", "形容詞": "i_adj", "い形容詞": "i_adj",
    "な형용사": "na_adj", "형용동사": "na_adj", "形状詞": "na_adj", "形容動詞": "na_adj", "な形容詞": "na_adj",
    "부사": "adverb", "副詞": "adverb",
    "대명사": "pronoun", "代名詞": "pronoun",
    "조사": "particle", "助詞": "particle",
    "조동사": "auxiliary", "助動詞": "auxiliary",
    "접속사": "conjunction", "接続詞": "conjunction",
    "감탄사": "interjection", "感動詞": "interjection",
    "연체사": "prenominal", "連体詞": "prenominal",
    "접두사": "prefix", "接頭辞": "prefix",
    "접미사": "suffix", "接尾辞": "suffix",
    "조수사": "counter", "助数詞": "counter",
    "고유명사": "proper_noun", "固有名詞": "proper_noun",
    "표현": "expression", "관용구": "expression", "表現": "expression",
    "기타": "other",
}


def normalize_pos(value: str | None) -> str:
    if not value:
        return ""
    v = value.strip()
    if v in POS_LABELS:
        return v
    low = v.lower().replace("-", "_").replace(" ", "_")
    if low in POS_LABELS:
        return low
    return _ALIASES.get(v, "other")


def pos_family(pos: str) -> str:
    """중복 판정용 상위 분류: 같은 계열의 품사는 같은 단어로 본다."""
    if pos in ("i_adj", "na_adj"):
        return "adj"
    if pos in ("noun", "pronoun", "proper_noun", "counter"):
        return "noun"
    return pos
