"""사용자·초대 코드: users, invites. (사용자 데이터가 아니라 Owned 를 상속하지 않는다)"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 구글 계정 고유 번호(sub). 이메일은 바뀔 수 있어 로그인 식별은 sub 로 한다. 내 PC 모드 사용자는 비어 있음.
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    email: Mapped[str | None] = mapped_column(String(254))
    name: Mapped[str | None] = mapped_column(String(100))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # 이 값을 올리면 그 사용자의 모든 로그인(세션)이 끊긴다
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    # 사용자 본인의 Gemini API Key (서버 비밀키로 암호화해 보관, 화면에는 끝 4자리만)
    gemini_key_enc: Mapped[str | None] = mapped_column(Text)
    gemini_key_hint: Mapped[str | None] = mapped_column(String(8))
    invite_id: Mapped[int | None] = mapped_column(ForeignKey("invites.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 초대 코드 원문은 저장하지 않고 sha256 해시만 저장한다(만들 때 한 번만 화면에 보여 줌)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    code_hint: Mapped[str] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(String(100))
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(Integer)  # 만든 관리자 id(순환 참조를 피하려 외래키 없음)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
