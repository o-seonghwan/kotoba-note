"""daily_learning.mastered_total — 날짜별 누적 암기 완료 단어 수 스냅샷

Revision ID: 7c1e2d9a4b10
Revises: 25aa65894d63
Create Date: 2026-12-08 18:00:00

기존 행은 NULL로 둔다(과거 값을 추정해 채우지 않는다).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7c1e2d9a4b10"
down_revision: Union[str, Sequence[str], None] = "25aa65894d63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("daily_learning", schema=None) as batch_op:
        batch_op.add_column(sa.Column("mastered_total", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("daily_learning", schema=None) as batch_op:
        batch_op.drop_column("mastered_total")
