"""Pydantic 请求体与响应片段。"""

from typing import Optional

from pydantic import BaseModel, Field


class IntrinsicCalcIn(BaseModel):
    years: Optional[int] = Field(default=None, ge=1, le=20)
    wacc: float = Field(default=0.10, gt=0.0, lt=0.5)
    growth: float = Field(default=0.03, gt=-1.0, lt=1.0)
    terminal_g: float = Field(default=0.02, gt=-1.0, lt=0.5)


class RefreshIn(BaseModel):
    kinds: Optional[list[str]] = None
    years: Optional[int] = Field(default=None, ge=1, le=20)


class Meta(BaseModel):
    fetched_at: Optional[str] = None
    stale: bool = False
    stale_after_days: int = 30
    source: str = ""
    source_detail: dict = {}
    refresh: Optional[int] = None
    quote_stale: bool = False


class TaskOut(BaseModel):
    task_id: int
    code: str
    kinds: list[str]
    status: str
    steps: list = []
