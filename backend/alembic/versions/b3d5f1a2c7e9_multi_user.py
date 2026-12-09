"""여러 사용자 지원 — users·invites 테이블, 모든 사용자 데이터 테이블에 user_id

Revision ID: b3d5f1a2c7e9
Revises: 7c1e2d9a4b10
Create Date: 2026-12-09 17:00:00

기존 데이터는 모두 1번 사용자(관리자 = 기존 소유자)의 것으로 옮긴다. 데이터는 지우지 않는다.
이름·날짜 등의 '전체에서 하나' 제약은 '사용자마다 하나'로 바꾼다.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b3d5f1a2c7e9"
down_revision: Union[str, Sequence[str], None] = "7c1e2d9a4b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 이름 없는 UNIQUE 제약을 지울 수 있도록 읽어 올 때 이름을 붙인다
NC = {"uq": "uq_%(table_name)s_%(column_0_name)s"}

TABLES = [
    "words", "word_readings", "word_meanings", "word_examples", "word_conjugations", "word_relations", "tags",
    "word_tags", "wordbooks", "wordbook_words", "sources", "word_sources", "songs", "song_words", "scan_history",
    "review_cards", "review_logs", "quiz_sessions", "quiz_results", "reading_passages", "daily_learning",
    "settings", "ai_cache",
]
# (테이블, 지울 기존 제약 이름, 새 제약 이름, 새 제약 열)
UNIQUE_CHANGES = [
    ("words", "uq_words_identity", "uq_words_identity", ["user_id", "lemma_norm", "reading_norm", "pos", "sense_group"]),
    ("tags", "uq_tags_name", "uq_tags_user_name", ["user_id", "name"]),
    ("wordbooks", "uq_wordbooks_name", "uq_wordbooks_user_name", ["user_id", "name"]),
    ("songs", "uq_songs_external_id", "uq_songs_user_external", ["user_id", "external_id"]),
    ("scan_history", "uq_scan_image_model", "uq_scan_image_model", ["user_id", "image_hash", "model"]),
    ("daily_learning", "uq_daily_learning_date", "uq_daily_user_date", ["user_id", "date"]),
    ("settings", "uq_settings_key", "uq_settings_user_key", ["user_id", "key"]),
    ("ai_cache", "uq_ai_cache_cache_key", "uq_ai_cache_user_key", ["user_id", "cache_key"]),
]


def upgrade() -> None:
    op.create_table(
        "invites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("code_hint", sa.String(length=8), nullable=False),
        sa.Column("note", sa.String(length=100), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=False),
        sa.Column("used_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("google_sub", sa.String(length=64), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("is_admin", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("session_version", sa.Integer(), nullable=False),
        sa.Column("gemini_key_enc", sa.Text(), nullable=True),
        sa.Column("gemini_key_hint", sa.String(length=8), nullable=True),
        sa.Column("invite_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["invite_id"], ["invites.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("google_sub"),
    )
    # 1번 사용자 = 기존 데이터의 소유자이자 관리자. 구글 로그인 시 ADMIN_EMAIL 계정이 이 사용자와 연결된다.
    op.execute("INSERT INTO users (id, name, is_admin, is_active, session_version) VALUES (1, '관리자', 1, 1, 1)")

    for t in TABLES:
        with op.batch_alter_table(t, naming_convention=NC, recreate="always") as b:
            b.add_column(sa.Column("user_id", sa.Integer(), nullable=False, server_default="1"))
    for t in TABLES:
        with op.batch_alter_table(t, naming_convention=NC, recreate="always") as b:
            b.alter_column("user_id", existing_type=sa.Integer(), existing_nullable=False, server_default=None)
            b.create_foreign_key(f"fk_{t}_user_id_users", "users", ["user_id"], ["id"], ondelete="CASCADE")
            b.create_index(f"ix_{t}_user_id", ["user_id"], unique=False)
            for table, old, new, cols in UNIQUE_CHANGES:
                if table == t:
                    b.drop_constraint(old, type_="unique")
                    b.create_unique_constraint(new, cols)


def downgrade() -> None:
    # 여러 사용자의 데이터를 한 사람 것으로 합칠 수 없으므로 되돌리기는 지원하지 않는다(업그레이드 전 자동 백업을 쓰세요).
    raise NotImplementedError("여러 사용자 지원 이전으로 되돌릴 수 없습니다. pre-migration 백업으로 복구하세요.")
