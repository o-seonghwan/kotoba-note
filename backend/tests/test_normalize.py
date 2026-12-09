from app.nlp.normalize import (
    clean, has_kanji, hira_to_kata, is_kana_only, kata_to_hira, normalize_meaning, normalize_reading, split_meanings,
)
from app.nlp.pos import normalize_pos, pos_family


def test_nfkc_and_spaces():
    assert clean(" 食べる\u3000") == "食べる"
    assert clean("ｶﾀｶﾅ") == "カタカナ"  # 반각 → 전각
    assert clean("ＡＢＣ１２") == "ABC12"


def test_kana_conversion():
    assert kata_to_hira("タベル") == "たべる"
    assert hira_to_kata("たべる") == "タベル"
    assert normalize_reading(" ア イ ") == "あい"
    assert kata_to_hira("コーヒー") == "こーひー"


def test_char_classes():
    assert has_kanji("食べる") and not has_kanji("たべる")
    assert is_kana_only("たべる") and is_kana_only("コーヒー") and not is_kana_only("食べる")


def test_meanings():
    assert split_meanings("먹다, 마시다; 먹다 / 들이키다") == ["먹다", "마시다", "들이키다"]
    assert normalize_meaning(" 먹 다! ") == "먹다"


def test_pos():
    assert normalize_pos("동사") == "verb"
    assert normalize_pos("形容詞") == "i_adj"
    assert normalize_pos("na_adj") == "na_adj"
    assert normalize_pos("모르는품사") == "other"
    assert pos_family("i_adj") == pos_family("na_adj")
