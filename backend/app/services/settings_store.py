"""사용자 설정 (settings 테이블, key/value JSON). 저장되지 않은 키는 기본값을 쓴다."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Setting

DEFAULTS: dict[str, Any] = {
    # 화면
    "theme": "light",                 # light / dark / system
    "jp_font_scale": 1.0,             # 일본어 글자 크기 배율 0.8~1.6
    "show_furigana": True,
    "word_view": "card",              # card / table
    # 일일 목표
    "goal_new_words": 10,
    "goal_review_words": 30,
    "goal_listening": 10,
    "goal_minutes": 20,
    # 개인정보·AI
    "store_scan_images": False,       # 원본 이미지 영구 저장 (기본 비활성화)
    "ai_notice_acknowledged": False,  # 외부 AI 전송 안내 확인 여부
    # 암기 완료 판정 기준 (설정 화면에서 확인 가능)
    "mastery_min_streak": 3,
    "mastery_min_accuracy": 0.8,
    "mastery_min_interval_days": 21,
    # 학습
    "tts_rate": 1.0,
    "tts_voice": "",
}

LIMITS: dict[str, tuple[float, float]] = {
    "jp_font_scale": (0.8, 1.6), "goal_new_words": (0, 500), "goal_review_words": (0, 2000),
    "goal_listening": (0, 500), "goal_minutes": (0, 600), "mastery_min_streak": (1, 20),
    "mastery_min_accuracy": (0.5, 1.0), "mastery_min_interval_days": (1, 365), "tts_rate": (0.5, 2.0),
}
CHOICES: dict[str, tuple[str, ...]] = {"theme": ("light", "dark", "system"), "word_view": ("card", "table")}


def get_all(db: Session) -> dict[str, Any]:
    values = dict(DEFAULTS)
    for row in db.scalars(select(Setting)).all():
        if row.key in DEFAULTS:
            values[row.key] = row.value
    return values


def get(db: Session, key: str) -> Any:
    row = db.scalar(select(Setting).where(Setting.key == key))
    return row.value if row else DEFAULTS.get(key)


def validate(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise ValueError(f"알 수 없는 설정 항목입니다: {key}")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key} 값은 참/거짓이어야 합니다.")
    elif isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} 값은 숫자여야 합니다.")
        lo, hi = LIMITS.get(key, (float("-inf"), float("inf")))
        if not lo <= value <= hi:
            raise ValueError(f"{key} 값은 {lo}~{hi} 사이여야 합니다.")
        if isinstance(default, int) and not isinstance(default, bool):
            value = int(value)
    elif isinstance(default, str):
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError(f"{key} 값이 올바르지 않습니다.")
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} 값은 {', '.join(CHOICES[key])} 중 하나여야 합니다.")
    return value


def update(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    clean = {k: validate(k, v) for k, v in changes.items()}
    for key, value in clean.items():
        row = db.scalar(select(Setting).where(Setting.key == key))
        if row:
            row.value = value
        else:
            db.add(Setting(key=key, value=value))
    db.flush()
    return get_all(db)
