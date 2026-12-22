"""
app.database 跟 app.ai.client 在 import 當下就會讀環境變數
（DATABASE_URL 沒設會直接 raise，GEMINI_API_KEY 用 os.environ[...] 取值），
所以要在任何 app.* 被 import 之前先把這兩個補上，不然收集測試時就會整包失敗。
DATABASE_URL 指到 SQLite in-memory：SQLAlchemy 對 sqlite:///:memory: 預設用
SingletonThreadPool（同一條執行緒共用同一個連線），所以同一個 engine 底下
開的多個 Session 看到的是同一份資料，不需要額外接 StaticPool。
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("GEMINI_API_KEY", "dummy-key-for-tests")

import pytest

from app.database import Base, SessionLocal, engine
from app.models import User, LeaveType, LeaveRecord  # noqa: F401  要 import 到才會註冊進 Base.metadata


@pytest.fixture()
def db():
    """每個測試函式都拿到乾淨的資料表（測完就整個砍掉重建）"""
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def make_user(db):
    """建立測試用 User，預設值都可以被 override；每次呼叫帳號/信箱/身分證自動遞增避免撞唯一值"""
    counter = {"n": 0}

    def _make(**overrides):
        counter["n"] += 1
        n = counter["n"]
        defaults = dict(
            username=f"T{n:04d}",
            password="x",
            name=f"測試員工{n}",
            role="employee",
            email=f"test{n}@example.com",
            gender="男",
            id_number=f"A{n:09d}",
            hire_date="2020-01-01",
            birth_date="1990-01-01",
        )
        defaults.update(overrides)
        user = User(**defaults)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return _make


@pytest.fixture()
def make_leave_type(db):
    def _make(**overrides):
        defaults = dict(code="annual", name="特休", quota_type="seniority", quota_hours=None, sort_order=1)
        defaults.update(overrides)
        lt = LeaveType(**defaults)
        db.add(lt)
        db.commit()
        return lt

    return _make


@pytest.fixture()
def make_leave(db):
    def _make(user, **overrides):
        defaults = dict(
            user_id=user.id,
            type="annual",
            start_date="2026-01-01",
            end_date="2026-01-01",
            hours=8,
            reason="測試用",
            status="已通過",
        )
        defaults.update(overrides)
        leave = LeaveRecord(**defaults)
        db.add(leave)
        db.commit()
        db.refresh(leave)
        return leave

    return _make
