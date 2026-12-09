"""사용자별 데이터 분리(멀티 사용자).

- 모든 사용자 데이터 테이블은 `Owned` 를 상속해 `user_id` 열을 가진다.
- 요청마다 `current_user_id` 에 로그인한 사용자 id 를 넣으면,
  · 조회·수정·삭제(ORM) 에는 자동으로 `user_id = 현재 사용자` 조건이 붙고 (`with_loader_criteria`)
  · 새로 저장하는 행에는 자동으로 현재 사용자 id 가 들어간다(열 기본값).
- 사용자 정보 없이 사용자 데이터에 접근하면 오류를 낸다(실수로 다른 사람 데이터가 섞이는 것을 막기 위함).
- 관리자 전체 백업처럼 모든 사용자 데이터를 다뤄야 할 때만 `all_users()` 안에서 실행한다.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from sqlalchemy import ForeignKey, event
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, declared_attr, mapped_column, with_loader_criteria

LOCAL_USER_ID = 1  # 내 PC 전용 모드의 사용자이자, 기존 데이터의 소유자(관리자)

current_user_id: ContextVar[int | None] = ContextVar("current_user_id", default=None)
_bypass: ContextVar[bool] = ContextVar("tenancy_bypass", default=False)


class TenancyError(RuntimeError):
    pass


def _require_user_id() -> int:
    uid = current_user_id.get()
    if uid is None:
        raise TenancyError("사용자 정보 없이 사용자 데이터를 저장하려고 했습니다.")
    return uid


class Owned:
    """사용자 데이터 테이블에 섞어 쓰는 클래스. user_id 를 자동으로 채운다."""

    @declared_attr
    def user_id(cls) -> Mapped[int]:  # noqa: N805
        return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=_require_user_id)


@contextmanager
def as_user(user_id: int) -> Iterator[None]:
    token = current_user_id.set(user_id)
    try:
        yield
    finally:
        current_user_id.reset(token)


@contextmanager
def all_users() -> Iterator[None]:
    """사용자 구분 없이 전체 데이터를 다룬다(관리자 전체 백업·회원 삭제 등에서만)."""
    token = _bypass.set(True)
    try:
        yield
    finally:
        _bypass.reset(token)


@event.listens_for(Session, "do_orm_execute")
def _scope_to_user(state: ORMExecuteState) -> None:
    if _bypass.get() or state.is_column_load:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    uid = current_user_id.get()
    if uid is None:
        # 사용자 테이블이 포함된 문장인지와 관계없이 막지는 않는다(예: users 조회).
        # 대신 사용자 데이터 테이블은 존재하지 않는 id(0)로 걸러 아무것도 보이지 않게 한다.
        uid = 0
    state.statement = state.statement.options(
        with_loader_criteria(Owned, lambda cls: cls.user_id == uid, include_aliases=True)
    )
