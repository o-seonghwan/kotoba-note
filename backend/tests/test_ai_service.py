"""AI 공통 처리: 응답 검증, 재시도, 시간 초과·호출 제한, 캐싱, AI 비활성화."""
import pytest

from app.ai import errors, service
from app.ai.scan_schema import ScanResult
from tests.fakes import FakeProvider


@pytest.fixture(autouse=True)
def _reset():
    service.rate_limiter.reset()
    yield
    service.set_provider_override(None)
    service.rate_limiter.reset()


def gen(db, provider, **kw):
    service.set_provider_override(provider)
    return service.generate(db, task="t", system="s", prompt="p", response_model=ScanResult, sleep=lambda _: None, **kw)


def test_valid_json_and_code_fence(db):
    r, cached = gen(db, FakeProvider(['```json\n{"words":[{"surface":"猫","meanings_ko":"고양이"}]}\n```']))
    assert r.words[0].meanings_ko == ["고양이"] and cached is False


def test_parse_failure_retries_then_succeeds(db):
    p = FakeProvider(["이건 JSON이 아님", {"words": []}])
    r, _ = gen(db, p)
    assert len(p.calls) == 2 and r.words == []


def test_parse_failure_exhausts_retries(db):
    p = FakeProvider(["x", "y", "z"])
    with pytest.raises(errors.AIBadResponse):
        gen(db, p)
    assert len(p.calls) == 3  # 1회 + 재시도 2회 (AI_MAX_RETRIES 기본값)


def test_timeout_and_rate_limit_retry(db):
    p = FakeProvider([errors.AITimeout(), errors.AIRateLimited(), {"words": []}])
    gen(db, p)
    assert len(p.calls) == 3


def test_auth_error_not_retried(db):
    p = FakeProvider([errors.AIAuthError(), {"words": []}])
    with pytest.raises(errors.AIAuthError):
        gen(db, p)
    assert len(p.calls) == 1


def test_cache_avoids_second_call(db):
    p = FakeProvider([{"words": [{"surface": "犬"}]}])
    gen(db, p, cache_payload="same")
    db.commit()
    r, cached = gen(db, p, cache_payload="same")
    assert cached and r.words[0].surface == "犬" and len(p.calls) == 1


def test_app_rate_limiter(db, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "ai_max_calls_per_minute", 1)
    gen(db, FakeProvider([{"words": []}]), use_cache=False)
    with pytest.raises(errors.AIRateLimited):
        gen(db, FakeProvider([{"words": []}]), use_cache=False)


def test_ai_disabled_raises_unavailable(db):
    service.set_provider_override(None)
    with pytest.raises(errors.AIUnavailable):
        service.get_provider()


def test_sdk_error_classification():
    from app.ai.provider import _classify

    class E(Exception):
        def __init__(self, code):
            self.status_code = code
    assert isinstance(_classify(E(429)), errors.AIRateLimited)
    assert isinstance(_classify(E(401)), errors.AIAuthError)
    assert isinstance(_classify(E(404)), errors.AIModelError)
    assert isinstance(_classify(E(503)), errors.AIServerError)

    class APITimeoutError(Exception):
        pass
    assert isinstance(_classify(APITimeoutError()), errors.AITimeout)
