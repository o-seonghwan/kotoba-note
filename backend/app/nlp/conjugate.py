"""동사·형용사 활용 — 규칙 기반 (AI 불필요). UI·DB와 분리된 순수 함수.

동사 그룹
  1그룹(5단, godan): 어미가 う단(う く ぐ す つ ぬ ぶ む る). 어미의 단을 바꿔 활용.
  2그룹(1단, ichidan): 〜いる/〜える 로 끝나는 동사 대부분. る를 떼고 붙임.
  3그룹(불규칙): する(〜する 포함), 来る.
예외: 行く(て/た형 行って·行った), ある(ない형 ない, 가능·수동·사역형 없음), くださる·いらっしゃる·おっしゃる·なさる·ござる(ます형·명령형 い),
     帰る·入る·走る·知る 처럼 모양은 2그룹이지만 1그룹인 동사는 그룹 정보(형태소 사전)로 구분한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

VERB_FORMS = ["dictionary", "masu", "te", "ta", "nai", "potential", "passive", "causative", "volitional", "imperative", "conditional"]
ADJ_FORMS = ["present", "negative", "past", "past_negative", "te"]

FORM_LABEL = {
    "dictionary": "사전형", "masu": "ます형", "te": "て형", "ta": "た형", "nai": "ない형", "potential": "가능형",
    "passive": "수동형", "causative": "사역형", "volitional": "의지형", "imperative": "명령형", "conditional": "조건형(ば)",
    "present": "현재 긍정", "negative": "현재 부정", "past": "과거 긍정", "past_negative": "과거 부정", "te": "연결형(て)",
}
GROUP_LABEL = {"godan": "1그룹(5단)", "ichidan": "2그룹(1단)", "irregular": "3그룹(불규칙)", "i": "い형용사", "na": "な형용사"}

GROUP_RULES = {
    "godan": "어미가 う단(う·く·ぐ·す·つ·ぬ·ぶ·む·る)인 동사. 어미의 모음(단)을 바꿔 활용합니다. て·た형은 어미에 따라 음편(って·いて·いで·して·んで)이 생깁니다.",
    "ichidan": "〜いる·〜える로 끝나는 동사 대부분. 끝의 る를 떼고 ます·て·た·ない 등을 붙입니다.",
    "irregular": "する와 来る(및 〜する 동사)는 규칙이 따로 있어 형태를 외워야 합니다.",
    "i": "끝의 い를 떼고 くない·かった·くなかった·くて를 붙입니다. いい(良い)는 よ로 바뀝니다(よくない·よかった).",
    "na": "명사처럼 だ·ではない(じゃない)·だった·ではなかった·で를 붙입니다.",
}

# 어미별 (あ단, い단, え단, お단, て, た)
_GODAN = {
    "う": ("わ", "い", "え", "お", "って", "った"), "く": ("か", "き", "け", "こ", "いて", "いた"),
    "ぐ": ("が", "ぎ", "げ", "ご", "いで", "いだ"), "す": ("さ", "し", "せ", "そ", "して", "した"),
    "つ": ("た", "ち", "て", "と", "って", "った"), "ぬ": ("な", "に", "ね", "の", "んで", "んだ"),
    "ぶ": ("ば", "び", "べ", "ぼ", "んで", "んだ"), "む": ("ま", "み", "め", "も", "んで", "んだ"),
    "る": ("ら", "り", "れ", "ろ", "って", "った"),
}
_HONORIFIC = {"くださる", "いらっしゃる", "おっしゃる", "なさる", "ござる"}

_GODAN_RULE = {
    "masu": "어미 う단 → い단 + ます", "te": "어미에 따라 って/いて/いで/して/んで", "ta": "て형과 같은 음편 + た(だ)",
    "nai": "어미 う단 → あ단 + ない (う → わ)", "potential": "어미 う단 → え단 + る", "passive": "어미 う단 → あ단 + れる",
    "causative": "어미 う단 → あ단 + せる", "volitional": "어미 う단 → お단 + う", "imperative": "어미 う단 → え단",
    "conditional": "어미 う단 → え단 + ば", "dictionary": "기본형",
}
_ICHIDAN_RULE = {
    "masu": "る → ます", "te": "る → て", "ta": "る → た", "nai": "る → ない", "potential": "る → られる (구어에서 ‘ら’를 뺀 〜れる도 쓰임)",
    "passive": "る → られる", "causative": "る → させる", "volitional": "る → よう", "imperative": "る → ろ",
    "conditional": "る → れば", "dictionary": "기본형",
}


@dataclass
class Form:
    form_type: str
    label: str
    form: str
    reading: str
    rule: str
    irregular: bool = False
    accepted: list[str] = field(default_factory=list)  # 정답으로 인정할 다른 표기

    def to_dict(self) -> dict:
        return {"form_type": self.form_type, "label": self.label, "form": self.form, "reading": self.reading,
                "rule": self.rule, "irregular": self.irregular, "accepted": self.accepted}


class ConjugationError(ValueError):
    pass


def _swap(surface: str, reading: str, cut: int, suffix: str) -> tuple[str, str]:
    """표기와 읽기의 끝 cut 글자를 suffix 로 바꾼다. 표기 끝이 읽기 끝과 다르면(한자로만 쓴 경우) 읽기로 대신한다."""
    r = reading[:-cut] + suffix
    if surface.endswith(reading[-cut:]):
        return surface[:-cut] + suffix, r
    return r, r


def _verb_godan(s: str, r: str) -> list[Form]:
    end = r[-1]
    if end not in _GODAN:
        raise ConjugationError("1그룹 동사의 어미(う단)를 찾지 못했습니다.")
    a, i, e, o, te, ta = _GODAN[end]
    is_iku = r.endswith("いく") and (s.endswith("行く") or s.endswith("いく") or s.endswith("逝く"))
    is_aru = r == "ある"
    honor = r in _HONORIFIC or any(r.endswith(h) for h in _HONORIFIC)
    out: list[Form] = []

    def add(ft, suffix, irregular=False, rule=None):
        f, rd = _swap(s, r, 1, suffix)
        out.append(Form(ft, FORM_LABEL[ft], f, rd, rule or _GODAN_RULE[ft], irregular))

    out.append(Form("dictionary", FORM_LABEL["dictionary"], s, r, "기본형"))
    add("masu", ("い" if honor else i) + "ます", honor, "존경 동사 예외: る → います" if honor else None)
    add("te", "って" if is_iku else te, is_iku, "行く 예외: 行って" if is_iku else None)
    add("ta", "った" if is_iku else ta, is_iku, "行く 예외: 行った" if is_iku else None)
    if is_aru:
        out.append(Form("nai", FORM_LABEL["nai"], "ない", "ない", "ある 예외: ない (あらない ×)", True))
    else:
        add("nai", a + "ない")
    if not is_aru:  # ある 는 가능·수동·사역형을 쓰지 않는다 (あれる·あられる·あらせる ×) — 표에서 뺀다
        add("potential", e + "る")
        add("passive", a + "れる")
        add("causative", a + "せる")
    add("volitional", o + "う")
    add("imperative", "い" if honor else e, honor, "존경 동사 예외: る → い" if honor else None)
    add("conditional", e + "ば")
    return out


def _verb_ichidan(s: str, r: str) -> list[Form]:
    if not r.endswith("る"):
        raise ConjugationError("2그룹 동사는 る로 끝나야 합니다.")
    sfx = {"masu": "ます", "te": "て", "ta": "た", "nai": "ない", "potential": "られる", "passive": "られる",
           "causative": "させる", "volitional": "よう", "imperative": "ろ", "conditional": "れば"}
    out = [Form("dictionary", FORM_LABEL["dictionary"], s, r, "기본형")]
    for ft in VERB_FORMS[1:]:
        f, rd = _swap(s, r, 1, sfx[ft])
        out.append(Form(ft, FORM_LABEL[ft], f, rd, _ICHIDAN_RULE[ft]))
    return out


_SURU = {"dictionary": "する", "masu": "します", "te": "して", "ta": "した", "nai": "しない", "potential": "できる",
         "passive": "される", "causative": "させる", "volitional": "しよう", "imperative": "しろ", "conditional": "すれば"}
_KURU = {"dictionary": "くる", "masu": "きます", "te": "きて", "ta": "きた", "nai": "こない", "potential": "こられる",
         "passive": "こられる", "causative": "こさせる", "volitional": "こよう", "imperative": "こい", "conditional": "くれば"}


def _verb_irregular(s: str, r: str) -> list[Form]:
    out = []
    if r.endswith("する"):
        ps, pr = (s[:-2] if s.endswith("する") else s), r[:-2]
        for ft in VERB_FORMS:
            sfx = _SURU[ft]
            rule = "する 불규칙" + (" (가능형은 できる)" if ft == "potential" else "")
            accepted = [ps + "しろ", ps + "せよ"] if ft == "imperative" else []
            out.append(Form(ft, FORM_LABEL[ft], ps + sfx, pr + sfx, rule, ft != "dictionary", accepted))
        return out
    if r.endswith("くる"):
        pr = r[:-2]
        kanji = s.endswith("来る")
        ps = s[:-2] if kanji else pr
        for ft in VERB_FORMS:
            kr = _KURU[ft]
            form = ps + ("来" + kr[1:] if kanji else kr)
            out.append(Form(ft, FORM_LABEL[ft], form, pr + kr, f"来る 불규칙 (来 읽기: {kr[0]})", ft != "dictionary"))
        return out
    raise ConjugationError("3그룹 동사는 する·来る(〜する 포함)만 해당합니다.")


def conjugate_verb(surface: str, reading: str, group: str) -> list[Form]:
    if not reading:
        raise ConjugationError("읽기(히라가나)가 없어 활용형을 만들 수 없습니다.")
    if group == "godan":
        return _verb_godan(surface, reading)
    if group == "ichidan":
        return _verb_ichidan(surface, reading)
    if group == "irregular":
        return _verb_irregular(surface, reading)
    raise ConjugationError("동사 그룹을 알 수 없습니다. 단어 수정 화면에서 그룹을 지정해 주세요.")


def conjugate_i_adj(surface: str, reading: str) -> list[Form]:
    if not reading.endswith("い"):
        raise ConjugationError("い형용사는 い로 끝나야 합니다.")
    good = reading in ("いい", "よい") or reading.endswith(("のいい", "がいい"))
    out = [Form("present", FORM_LABEL["present"], surface, reading, "기본형")]
    if good:
        if surface == "いい" or surface.endswith("いい"):
            base_s = surface[:-2] + "よ"
        else:
            base_s = surface[:-1]
        base_r = reading[:-2] + "よ"
        for ft, sfx in (("negative", "くない"), ("past", "かった"), ("past_negative", "くなかった"), ("te", "くて")):
            out.append(Form(ft, FORM_LABEL[ft], base_s + sfx, base_r + sfx, "いい 예외: よ + " + sfx, True))
        return out
    for ft, sfx in (("negative", "くない"), ("past", "かった"), ("past_negative", "くなかった"), ("te", "くて")):
        f, rd = _swap(surface, reading, 1, sfx)
        out.append(Form(ft, FORM_LABEL[ft], f, rd, f"い → {sfx}"))
    return out


def conjugate_na_adj(surface: str, reading: str) -> list[Form]:
    s = surface[:-1] if surface.endswith("だ") else surface
    r = reading[:-1] if reading.endswith("だ") else reading
    rows = [("present", "だ", "+ だ", []), ("negative", "ではない", "+ ではない (회화: じゃない)", ["じゃない"]),
            ("past", "だった", "+ だった", []), ("past_negative", "ではなかった", "+ ではなかった (회화: じゃなかった)", ["じゃなかった"]),
            ("te", "で", "+ で", [])]
    return [Form(ft, FORM_LABEL[ft], s + sfx, r + sfx, rule, False, [s + a for a in alt]) for ft, sfx, rule, alt in rows]


def conjugate(surface: str, reading: str | None, pos: str, group: str | None = None) -> tuple[str, list[Form]]:
    """(그룹 코드, 활용형 목록). 단어 품사가 동사·형용사가 아니면 ConjugationError."""
    reading = reading or ""
    if pos == "verb":
        return group or "", conjugate_verb(surface, reading, group or "")
    if pos == "i_adj":
        return "i", conjugate_i_adj(surface, reading or surface)
    if pos == "na_adj":
        return "na", conjugate_na_adj(surface, reading or surface)
    raise ConjugationError("동사·형용사만 활용 학습을 할 수 있습니다.")


def wrong_variants(surface: str, reading: str, pos: str, group: str | None, form_type: str) -> list[str]:
    """객관식 오답 선택지용: 다른 그룹 규칙을 잘못 적용한 형태(학습자가 흔히 하는 실수)."""
    out: list[str] = []
    if pos != "verb":
        return out
    for g in ("godan", "ichidan"):
        if g == group:
            continue
        try:
            forms = {f.form_type: f.form for f in conjugate_verb(surface, reading, g)}
        except ConjugationError:
            continue
        if form_type in forms:
            out.append(forms[form_type])
    return out
