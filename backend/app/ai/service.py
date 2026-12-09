"""AI 호출 공통 처리: 공급자 선택, 호출 제한, 재시도, 응답 검증, 캐싱.

- 응답은 Pydantic 모델로 검증한다. 형식이 틀리면 재시도하고, 그래도 실패하면 AIBadResponse.
- 같은 (작업, 모델, 입력) 은 ai_cache 에서 꺼내 API 호출을 아낀다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import deque
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import errors
from app.ai.provider import AIProvider, GeminiProvider, ImageInput
from app.config import get_settings
from app.models import AICache

log = logging.getLogger("kotoba.ai")
T = TypeVar("T", bound=BaseModel)

_provider_override: AIProvider | None = None
_provider_cache: dict[tuple[str, str], AIProvider] = {}


def set_provider_override(provider: AIProvider | None) -> None:
    """테스트 전용: 가짜 공급자를 주입한다."""
    global _provider_override
    _provider_override = provider


def get_provider() -> AIProvider:
    if _provider_override is not None:
        return _provider_override
    s = get_settings()
    if not s.ai_enabled:
        raise errors.AIUnavailable()
    key = (s.gemini_model, hashlib.sha256(s.gemini_api_key.get_secret_value().encode()).hexdigest())
    if key not in _provider_cache:
        _provider_cache[key] = GeminiProvider(s.gemini_api_key.get_secret_value(), s.gemini_model)
    return _provider_cache[key]


def ai_available() -> bool:
    return _provider_override is not None or get_settings().ai_enabled


class RateLimiter:
    """분당 호출 수 제한 (프로세스 내). 한도를 넘으면 AIRateLimited."""

    def __init__(self) -> None:
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self, per_minute: int) -> None:
        now = time.monotonic()
        with self._lock:
            while self._calls and now - self._calls[0] > 60:
                self._calls.popleft()
            if len(self._calls) >= per_minute:
                raise errors.AIRateLimited("요청이 너무 많습니다. 잠시 후 다시 시도해 주세요. (앱의 분당 AI 호출 한도)")
            self._calls.append(now)

    def reset(self) -> None:
        with self._lock:
            self._calls.clear()


rate_limiter = RateLimiter()


def cache_key(task: str, model: str, payload: str) -> str:
    return hashlib.sha256(f"{task}\x00{model}\x00{payload}".encode()).hexdigest()


def _extract_json(text: str) -> str:
    """```json ... ``` 같은 감싸기가 있으면 벗긴다."""
    t = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", t, re.S)
    return m.group(1) if m else t


def parse_response(text: str, model_cls: type[T]) -> T:
    try:
        return model_cls.model_validate_json(_extract_json(text))
    except (ValidationError, json.JSONDecodeError, ValueError) as exc:
        raise errors.AIBadResponse() from exc


def generate(db: Session | None, *, task: str, system: str, prompt: str, response_model: type[T],
             images: list[ImageInput] | None = None, cache_payload: str | None = None,
             use_cache: bool = True, sleep=time.sleep) -> tuple[T, bool]:
    """AI에 구조화된 JSON 생성을 요청한다. (결과, 캐시 사용 여부) 를 돌려준다."""
    s = get_settings()
    provider = get_provider()
    key = cache_key(task, provider.model, cache_payload if cache_payload is not None else prompt)

    if db is not None and use_cache:
        row = db.scalar(select(AICache).where(AICache.cache_key == key))
        if row:
            try:
                result = response_model.model_validate(row.response)
                row.hit_count += 1
                db.flush()
                return result, True
            except ValidationError:
                db.delete(row)  # 스키마가 바뀐 옛 캐시
                db.flush()

    schema = response_model.model_json_schema()
    attempts = s.ai_max_retries + 1
    last: errors.AIError | None = None
    for attempt in range(attempts):
        rate_limiter.acquire(s.ai_max_calls_per_minute)
        started = time.monotonic()
        try:
            text = provider.generate_json(system=system, prompt=prompt, schema=schema, images=images,
                                          timeout=s.ai_timeout_seconds)
            result = parse_response(text, response_model)
            log.info("AI %s 성공 (모델=%s, %.1fs, 시도 %d)", task, provider.model, time.monotonic() - started, attempt + 1)
            break
        except errors.AIError as exc:
            last = exc
            log.warning("AI %s 실패: %s (시도 %d/%d)", task, type(exc).__name__, attempt + 1, attempts)
            if not exc.retryable or attempt == attempts - 1 or isinstance(exc, errors.AIRateLimited) and "앱의" in exc.message:
                raise
            sleep(min(2 ** attempt, 8))
    else:  # pragma: no cover
        raise last or errors.AIError()

    if db is not None and use_cache:
        try:
            with db.begin_nested():
                db.add(AICache(cache_key=key, task=task, model=provider.model, response=result.model_dump(mode="json")))
        except IntegrityError:
            pass
    return result, False
