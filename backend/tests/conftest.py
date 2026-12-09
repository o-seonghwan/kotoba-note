"""테스트 공통 설정 — 테스트마다 임시 SQLite DB를 쓴다. 실제 API Key·실제 DB를 사용하지 않는다."""
import os

os.environ["RUN_MIGRATIONS_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database import Base, get_db, make_engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.tenancy import LOCAL_USER_ID, current_user_id  # noqa: E402


@pytest.fixture(autouse=True)
def _as_local_user():
    """테스트에서 서비스 함수를 직접 부를 때도 1번 사용자(내 PC 모드)로 동작하게 한다."""
    token = current_user_id.set(LOCAL_USER_ID)
    yield
    current_user_id.reset(token)


@pytest.fixture()
def engine(tmp_path):
    eng = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng)() as s:  # 마이그레이션과 같이 1번 사용자(관리자)를 만든다
        s.add(User(id=LOCAL_USER_ID, name="관리자", is_admin=True))
        s.commit()
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    s = Session()
    yield s
    s.close()


@pytest.fixture()
def client(engine):
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
