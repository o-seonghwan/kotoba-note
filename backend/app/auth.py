"""1인용 로그인 — 비밀번호 해시(scrypt), 서명된 세션 쿠키(HMAC-SHA256), 로그인 실패 횟수 제한.

- 비밀번호 원문은 어디에도 저장하지 않는다. 환경변수에는 해시(APP_PASSWORD_HASH)만 둔다.
- 세션 쿠키: HttpOnly(스크립트가 못 읽음) · SameSite=Lax · https 에서는 Secure.
- 외부 라이브러리 없이 표준 라이브러리만 쓴다.

해시 만들기:  python -m app.auth   (비밀번호를 두 번 입력 → APP_PASSWORD_HASH, SESSION_SECRET 출력)
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import deque

from app.config import get_settings

log = logging.getLogger("kotoba.auth")

COOKIE = "kotoba_session"
_N, _R, _P = 2**14, 8, 1  # scrypt 비용(약 16MB 메모리)
MIN_PASSWORD_LEN = 8

# 로그인 실패 제한: 같은 IP에서 15분 동안 5번 틀리면 잠금.
# IP는 프록시 헤더로 속일 수 있으므로 전체 합계도 15분 20번으로 제한한다(1인용이라 감수).
MAX_FAILS = 5
MAX_FAILS_TOTAL = 20
WINDOW_SEC = 15 * 60
_ALL = "*"


class AuthError(Exception):
    pass


# ───────────── 비밀번호 해시 ─────────────

def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LEN:
        raise AuthError(f"비밀번호는 {MIN_PASSWORD_LEN}자 이상이어야 합니다.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    # 환경변수에 넣기 쉽도록 $·+·/ 없이 콜론과 16진수만 쓴다
    return f"scrypt:{_N}:{_R}:{_P}:{salt.hex()}:{dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt_hex, dk_hex = stored.strip().split(":")
        if kind != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p),
                            dklen=len(dk_hex) // 2)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


# ───────────── 세션 토큰 ─────────────

_fallback_secret = secrets.token_hex(32)
_warned = False


def _secret() -> bytes:
    global _warned
    s = get_settings().session_secret
    if s and s.get_secret_value().strip():
        return s.get_secret_value().strip().encode()
    if not _warned:
        log.warning("SESSION_SECRET 이 없어 임시 값을 씁니다. 서버를 다시 시작하면 다시 로그인해야 합니다.")
        _warned = True
    return _fallback_secret.encode()


def _sign(payload: str) -> str:
    return hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(user_id: int, session_version: int, now: float | None = None) -> str:
    """세션 토큰: v2.사용자id.세션버전.만료시각.임의값.서명 — 서명이 맞고 만료 전이어야 유효."""
    exp = int((now or time.time()) + get_settings().session_days * 86400)
    payload = f"v2.{int(user_id)}.{int(session_version)}.{exp}.{secrets.token_hex(8)}"
    return f"{payload}.{_sign(payload)}"


def parse_token(token: str | None, now: float | None = None) -> tuple[int, int] | None:
    """유효하면 (사용자 id, 세션 버전), 아니면 None."""
    if not token or len(token) > 300:
        return None
    parts = token.split(".")
    if len(parts) != 6 or parts[0] != "v2":
        return None
    payload, sig = ".".join(parts[:5]), parts[5]
    if not hmac.compare_digest(_sign(payload), sig):
        return None
    try:
        uid, sv, exp = int(parts[1]), int(parts[2]), int(parts[3])
    except ValueError:
        return None
    if exp <= (now or time.time()):
        return None
    return uid, sv


# ───────────── 로그인 실패 제한 ─────────────

_fails: dict[str, deque[float]] = {}
_lock = threading.Lock()


def _remaining(key: str, limit: int, now: float) -> int:
    q = _fails.get(key)
    if not q:
        return 0
    while q and q[0] <= now - WINDOW_SEC:
        q.popleft()
    if len(q) >= limit:
        return int(q[-limit] + WINDOW_SEC - now) + 1
    return 0


def locked_for(ip: str, now: float | None = None) -> int:
    """잠겨 있으면 남은 초, 아니면 0."""
    now = now or time.time()
    with _lock:
        return max(_remaining(ip, MAX_FAILS, now), _remaining(_ALL, MAX_FAILS_TOTAL, now))


def record_fail(ip: str, now: float | None = None) -> None:
    now = now or time.time()
    with _lock:
        _fails.setdefault(ip, deque()).append(now)
        _fails.setdefault(_ALL, deque()).append(now)


def clear_fails(ip: str) -> None:
    with _lock:
        _fails.pop(ip, None)


def reset_all() -> None:
    """테스트용."""
    with _lock:
        _fails.clear()


if __name__ == "__main__":  # pragma: no cover - 대화형 도구
    import getpass
    import sys

    if "--secrets" in sys.argv:
        print()
        print("아래 두 줄을 Railway 서비스의 Variables 에 추가하세요(한 번 정하면 바꾸지 마세요).")
        print("SESSION_SECRET 을 바꾸면 모두 다시 로그인해야 하고, DATA_ENCRYPTION_KEY 를 바꾸면 저장된 사용자 Gemini Key를 다시 등록해야 합니다.")
        print()
        print(f"SESSION_SECRET={secrets.token_hex(32)}")
        print(f"DATA_ENCRYPTION_KEY={secrets.token_hex(32)}")
        raise SystemExit(0)

    print("코토바 노트 로그인 비밀번호를 정합니다(8자 이상). 입력한 글자는 화면에 보이지 않습니다.")
    pw = getpass.getpass("비밀번호: ")
    if pw != getpass.getpass("한 번 더: "):
        raise SystemExit("두 비밀번호가 다릅니다. 다시 실행해 주세요.")
    try:
        h = hash_password(pw)
    except AuthError as e:
        raise SystemExit(str(e))
    print()
    print("아래 두 줄을 Railway 서비스의 Variables 에 그대로 추가하세요(비밀번호 원문은 넣지 않습니다).")
    print()
    print(f"APP_PASSWORD_HASH={h}")
    print(f"SESSION_SECRET={secrets.token_hex(32)}")
