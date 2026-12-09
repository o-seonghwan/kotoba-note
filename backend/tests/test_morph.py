"""형태소 분석 기반 기본형 변환 (SudachiPy, AI 미사용)."""
import pytest

from app.nlp.morph import analyze_word, reading_of


@pytest.mark.parametrize("text,lemma,pos", [
    ("食べました", "食べる", "verb"),
    ("行った", "行く", "verb"),
    ("美しかった", "美しい", "i_adj"),
    ("飲んでいる", "飲む", "verb"),
    ("静かな", "静か", "na_adj"),
    ("勉強した", "勉強する", "verb"),
])
def test_conjugated_to_lemma(text, lemma, pos):
    info = analyze_word(text)
    assert info.lemma == lemma and info.pos == pos and info.conjugated


def test_verb_groups():
    assert analyze_word("行く").verb_group == "godan"
    assert analyze_word("食べる").verb_group == "ichidan"
    assert analyze_word("来る").verb_group == "irregular"
    assert analyze_word("勉強する").verb_group == "irregular"


def test_plain_words_unchanged():
    assert analyze_word("コーヒー").lemma == "コーヒー" and not analyze_word("コーヒー").conjugated
    assert analyze_word("経済").lemma == "経済"
    assert reading_of("食べる") == "たべる"
