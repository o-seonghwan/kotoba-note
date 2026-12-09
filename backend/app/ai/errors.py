"""AI 호출 오류. 각 오류는 사용자에게 보여줄 한국어 안내와 HTTP 상태 코드를 가진다."""
from __future__ import annotations


class AIError(Exception):
    status_code = 502
    retryable = False
    default_message = "AI 분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.default_message)
        self.message = message or self.default_message


class AIUnavailable(AIError):
    status_code = 503
    default_message = ("AI 기능이 꺼져 있습니다. backend/.env 파일에 GEMINI_API_KEY 를 설정한 뒤 서버를 다시 시작해 주세요. "
                       "단어장·학습 기능은 AI 없이도 사용할 수 있습니다.")


class AIAuthError(AIError):
    status_code = 502
    default_message = "Gemini API Key가 올바르지 않거나 권한이 없습니다. backend/.env 의 GEMINI_API_KEY 를 확인해 주세요."


class AIModelError(AIError):
    status_code = 502
    default_message = "설정한 Gemini 모델을 사용할 수 없습니다. backend/.env 의 GEMINI_MODEL 값을 공식 문서의 모델 ID로 바꿔 주세요."


class AIRateLimited(AIError):
    status_code = 429
    retryable = True
    default_message = "AI 호출 한도를 초과했습니다. 1분쯤 기다린 뒤 다시 시도해 주세요."


class AITimeout(AIError):
    status_code = 504
    retryable = True
    default_message = "AI 응답 시간이 초과되었습니다. 이미지를 잘라 범위를 줄이거나 잠시 후 다시 시도해 주세요."


class AIConnectionError(AIError):
    status_code = 502
    retryable = True
    default_message = "AI 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요."


class AIServerError(AIError):
    status_code = 502
    retryable = True
    default_message = "AI 서버에 일시적인 문제가 있습니다. 잠시 후 다시 시도해 주세요."


class AIBadResponse(AIError):
    status_code = 502
    retryable = True
    default_message = "AI 응답을 해석하지 못했습니다. 다시 시도해 주세요. 반복되면 이미지를 더 선명하게 찍어 주세요."


class AIBlocked(AIError):
    status_code = 422
    default_message = "AI가 이 요청을 처리하지 않았습니다(안전 정책 등). 다른 이미지로 시도해 주세요."
