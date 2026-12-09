"""AI 공급자 추상화.

GeminiProvider 는 공식 문서(2026-12, aistudio.google.com/docs)의 Interactions API 패턴을 따른다:
    client.interactions.create(model=..., input=[{"type":"text",...},{"type":"image","data":b64,"mime_type":...}],
                               response_format={"type":"text","mime_type":"application/json","schema": {...}})
테스트에서는 이 클래스를 가짜 공급자로 바꿔 실제 API Key 없이 동작을 검증한다.
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Protocol

from app.ai import errors

log = logging.getLogger("kotoba.ai")


@dataclass
class ImageInput:
    data: bytes
    mime_type: str


class AIProvider(Protocol):
    model: str

    def generate_json(self, *, system: str, prompt: str, schema: dict, images: list[ImageInput] | None = None,
                      timeout: float = 60) -> str:
        """JSON 문자열을 돌려준다. 실패 시 app.ai.errors 의 예외를 던진다."""
        ...


def _classify(exc: Exception) -> errors.AIError:
    """SDK 예외를 앱 오류로 변환한다 (SDK 내부 클래스에 직접 의존하지 않도록 상태 코드·이름으로 판단)."""
    name = type(exc).__name__
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if "Timeout" in name or (status is None and "timed out" in str(exc).lower()[:200]):
        return errors.AITimeout()
    if isinstance(status, int):
        if status == 429:
            return errors.AIRateLimited()
        if status in (401, 403):
            return errors.AIAuthError()
        if status == 404:
            return errors.AIModelError()
        if status == 400:
            return errors.AIError("AI 요청 형식이 올바르지 않습니다. 이미지 형식·크기를 확인해 주세요.")
        if status >= 500:
            return errors.AIServerError()
    if "Connection" in name or "ConnectError" in name:
        return errors.AIConnectionError()
    return errors.AIError()


class GeminiProvider:
    def __init__(self, api_key: str, model: str):
        from google import genai  # 지연 import: AI를 쓰지 않는 환경에서도 앱이 뜨도록

        self.model = model
        self._client = genai.Client(api_key=api_key)

    def generate_json(self, *, system: str, prompt: str, schema: dict, images: list[ImageInput] | None = None,
                      timeout: float = 60) -> str:
        parts: list[dict] = [{"type": "text", "text": prompt}]
        for img in images or []:
            parts.append({"type": "image", "data": base64.b64encode(img.data).decode("ascii"), "mime_type": img.mime_type})
        try:
            interaction = self._client.interactions.create(
                model=self.model,
                input=parts,
                system_instruction=system,
                response_format={"type": "text", "mime_type": "application/json", "schema": schema},
                timeout=timeout,
            )
        except errors.AIError:
            raise
        except Exception as exc:  # SDK·네트워크 오류
            mapped = _classify(exc)
            # 요청 본문(이미지·가사)·API Key는 기록하지 않는다
            log.warning("Gemini 호출 실패: %s (status=%s)", type(exc).__name__, getattr(exc, "status_code", None))
            raise mapped from exc
        status = str(getattr(interaction, "status", "") or "")
        text = getattr(interaction, "output_text", None)
        if not text:
            if "fail" in status.lower() or "block" in status.lower():
                raise errors.AIBlocked()
            raise errors.AIBadResponse("AI가 빈 응답을 보냈습니다. 다시 시도해 주세요.")
        return text
