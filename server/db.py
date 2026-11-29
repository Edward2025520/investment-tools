"""SQLite 引擎与会话工厂（惰性配置，便于测试换库）。"""

import contextlib
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


_engine = None
_session_factory = None


def configure(db_path: Optional[Path] = None):
    """按路径创建引擎（WAL）；重复调用会重建。"""
    global _engine, _session_factory
    from . import settings

    path = Path(db_path) if db_path else settings.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(_engine, "connect")
    def _pragmas(conn, _record):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def engine():
    return _engine or configure()


def init_db():
    from . import models  # noqa: F401  确保模型已注册

    Base.metadata.create_all(engine())


@contextlib.contextmanager
def session():
    """独立会话，异常回滚。"""
    factory = _session_factory or configure()
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
