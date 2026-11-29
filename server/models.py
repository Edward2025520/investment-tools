"""ORM 模型：股票主表、数据快照、刷新任务。"""

import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Security(Base):
    __tablename__ = "security"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    market: Mapped[str] = mapped_column(String(8), default="a")
    name: Mapped[str] = mapped_column(String(64), default="")
    sw1: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sw2: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sw3: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.now)
    last_viewed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


class Snapshot(Base):
    """某一模块某组参数的采集结果；params 为 JSON 字符串。"""

    __tablename__ = "snapshot"
    __table_args__ = (UniqueConstraint("code", "kind", "params", name="uq_snapshot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    params: Mapped[str] = mapped_column(Text, default="{}")
    fetched_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.now)
    payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(64), default="")
    source_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RefreshTask(Base):
    __tablename__ = "refresh_task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(16), index=True)
    kinds: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    steps: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.now)
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
