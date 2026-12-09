"""테스트 전용 가짜 AI 공급자. 실제 서비스 코드에서는 사용하지 않는다."""
from __future__ import annotations

import io
import json

from PIL import Image

from app.ai import errors


class FakeProvider:
    model = "fake-model"

    def __init__(self, responses):
        # responses: 문자열(JSON) / dict / 예외 인스턴스의 목록. 호출 순서대로 소비한다.
        self.responses = list(responses)
        self.calls: list[dict] = []

    def generate_json(self, *, system, prompt, schema, images=None, timeout=60):
        self.calls.append({"system": system, "prompt": prompt, "schema": schema, "images": images, "timeout": timeout})
        if not self.responses:
            raise AssertionError("예상보다 많은 AI 호출")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


def make_image(fmt: str = "PNG", size=(40, 30), color=(240, 240, 230)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


SAMPLE_SCAN = {
    "is_vocabulary_image": True,
    "image_note": None,
    "words": [
        {"surface": "食べました", "lemma": "食べる", "reading_hiragana": "たべる", "meanings_ko": ["먹다"], "pos": "verb",
         "jlpt_estimate": "N5", "example_sentence": "ご飯を食べました。", "example_translation": "밥을 먹었습니다.",
         "confidence": 0.95, "from_image": ["surface", "meaning", "example"]},
        {"surface": "美しかった", "lemma": "美しい", "reading_hiragana": "うつくしい", "meanings_ko": ["아름답다"],
         "pos": "i_adj", "confidence": 0.9, "from_image": ["surface"]},
        {"surface": "経済", "reading_hiragana": "けいざい", "meanings_ko": ["경제"], "pos": "noun",
         "example_sentence": "AI가 지어낸 예문입니다", "confidence": 0.55, "needs_review": True,
         "review_reason": "손글씨가 흐림", "from_image": ["surface", "reading"]},
        {"surface": "", "meanings_ko": ["버려질 항목"]},
    ],
}

_ = errors  # re-export 편의
