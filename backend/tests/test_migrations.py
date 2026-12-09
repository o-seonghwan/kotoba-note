"""Alembic 마이그레이션이 모델과 일치하고, 기존 데이터를 보존하는지 확인."""
from sqlalchemy import create_engine, inspect, text

from app.database import Base
from app.migrate import upgrade


def test_migration_creates_all_tables_and_keeps_data(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    upgrade(url)
    eng = create_engine(url)
    tables = set(inspect(eng).get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    assert len(tables) == 25  # 사용자 데이터 23 + users·invites
    with eng.begin() as c:
        c.execute(text("INSERT INTO words (user_id, surface, lemma, pos, favorite, sense_group, lemma_norm, reading_norm, status,"
                       " proficiency, study_count, correct_count, wrong_count, streak, field_origins, user_edited, extra)"
                       " VALUES (1,'猫','猫','noun',0,0,'猫','ねこ','unlearned',0,0,0,0,0,'{}','[]','{}')"))
    upgrade(url)  # 이미 최신이면 아무 것도 바꾸지 않음
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM words")).scalar() == 1
    eng.dispose()
