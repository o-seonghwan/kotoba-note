"""주관식 정답 비교 — 규칙 기반 (AI 불필요).

- 일본어: NFKC, 공백·문장부호 제거, 가타카나→히라가나 통일 (たべる = タベル = ﾀﾍﾞﾙ)
- 한국어: NFKC, 공백·문장부호 제거, 소문자. 등록된 뜻 여러 개를 모두 허용하고,
  '먹다(음식을)'처럼 괄호 설명이 붙은 뜻은 괄호를 뺀 형태도 허용, '먹다, 마시다'처럼 한 칸에 적힌 뜻은 나눠서 허용.
"""
from __future__ import annotations

import re

from app.nlp.normalize import normalize_meaning, normalize_reading, split_meanings

_JA_PUNCT = re.compile(r"[。、．，・！？!?「」『』（）()\[\]〜~.,]+")
_PAREN = re.compile(r"[(（\[][^)）\]]*[)）\]]")


def norm_ja(text: str | None) -> str:
    return _JA_PUNCT.sub("", normalize_reading(text))


def ko_variants(meaning: str) -> set[str]:
    out = set()
    for part in [meaning, *split_meanings(meaning)]:
        out.add(normalize_meaning(part))
        out.add(normalize_meaning(_PAREN.sub("", part)))
    out.discard("")
    return out


def check_ja(user: str | None, accepted: list[str]) -> bool:
    u = norm_ja(user)
    return bool(u) and any(u == norm_ja(a) for a in accepted if a)


def check_ko(user: str | None, accepted: list[str]) -> bool:
    u = normalize_meaning(_PAREN.sub("", user or "")) or normalize_meaning(user)
    if not u:
        return False
    return any(u in ko_variants(a) for a in accepted if a)


def check(user: str | None, accepted_ja: list[str], accepted_ko: list[str]) -> bool:
    return check_ja(user, accepted_ja) or check_ko(user, accepted_ko)
