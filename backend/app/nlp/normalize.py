"""일본어 표기 정규화 — 규칙 기반 (AI 불필요).

- 유니코드 NFKC 정규화 (전각 영숫자 → 반각, 반각 가나 → 전각)
- 공백·제로폭 문자 제거
- 가타카나 ↔ 히라가나 변환
"""
from __future__ import annotations

import re
import unicodedata

_SPACE_RE = re.compile(r"[\s​‌‍﻿　]+")
_HIRA_START, _HIRA_END = 0x3041, 0x3096
_KATA_START, _KATA_END = 0x30A1, 0x30F6
_KANA_OFFSET = _KATA_START - _HIRA_START

_KANJI_RE = re.compile(r"[一-鿿㐀-䶿々〆ヶ]")
_HIRA_RE = re.compile(r"[ぁ-ゟ]")
_KATA_RE = re.compile(r"[゠-ヿㇰ-ㇿ]")


def nfkc(text: str | None) -> str:
    return unicodedata.normalize("NFKC", text or "")


def clean(text: str | None) -> str:
    """NFKC + 모든 공백 제거 (일본어 단어 비교용)."""
    return _SPACE_RE.sub("", nfkc(text))


def squash_spaces(text: str | None) -> str:
    """NFKC + 연속 공백을 하나로 (한국어 뜻처럼 띄어쓰기가 의미 있는 텍스트용)."""
    return _SPACE_RE.sub(" ", nfkc(text)).strip()


def kata_to_hira(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if _KATA_START <= code <= _KATA_END:
            out.append(chr(code - _KANA_OFFSET))
        else:
            out.append(ch)
    return "".join(out)


def hira_to_kata(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if _HIRA_START <= code <= _HIRA_END:
            out.append(chr(code + _KANA_OFFSET))
        else:
            out.append(ch)
    return "".join(out)


def normalize_reading(text: str | None) -> str:
    """읽기 비교용: NFKC, 공백 제거, 가타카나→히라가나."""
    return kata_to_hira(clean(text))


def normalize_term(text: str | None) -> str:
    """표기 비교용: NFKC, 공백 제거. (한자/가나 표기 자체는 유지)"""
    return clean(text)


def has_kanji(text: str | None) -> bool:
    return bool(text and _KANJI_RE.search(text))


def is_kana_only(text: str | None) -> bool:
    t = clean(text)
    return bool(t) and all(_HIRA_RE.match(c) or _KATA_RE.match(c) or c == "ー" for c in t)


def is_katakana_only(text: str | None) -> bool:
    t = clean(text)
    return bool(t) and all(_KATA_RE.match(c) or c == "ー" for c in t)


def normalize_meaning(text: str | None) -> str:
    """한국어 뜻 비교용: NFKC, 공백·문장부호 제거, 소문자."""
    t = nfkc(text).lower()
    t = re.sub(r"[\s.,!?·~\-()\[\]{}'\"“”‘’/]+", "", t)
    return t


def split_meanings(text: str | None) -> list[str]:
    """'먹다, 마시다; 들이키다' → ['먹다', '마시다', '들이키다']"""
    if not text:
        return []
    parts = re.split(r"[,，、;；/\n]+", nfkc(text))
    seen: list[str] = []
    for p in parts:
        p = p.strip()
        if p and p not in seen:
            seen.append(p)
    return seen
