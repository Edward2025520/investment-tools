"""聚合工具：meta 拼装、行业映射读取、股票主表维护、年报文件清单。"""

import datetime
import json

from sqlalchemy import select

from .. import settings
from ..db import session
from ..models import Security
from tools.industry_profit import config as ip_config


def meta_dict(snap, refresh_tid=None, quote_stale: bool = False) -> dict:
    detail = {}
    if snap is not None and snap.source_detail:
        try:
            detail = json.loads(snap.source_detail)
        except ValueError:
            detail = {}
    return {
        "fetched_at": snap.fetched_at.isoformat(timespec="seconds") if snap and snap.fetched_at else None,
        "stale": snap is None or (snap.fetched_at is None) or _is_stale(snap.fetched_at),
        "stale_after_days": settings.TTL_DAYS,
        "source": (snap.source if snap else "") or "",
        "source_detail": detail,
        "refresh": refresh_tid,
        "quote_stale": quote_stale,
    }


def _is_stale(fetched_at) -> bool:
    from .cache import is_stale

    return is_stale(fetched_at)


def industry_info(code: str) -> dict:
    """只读已存在的行业映射缓存，不触发构建。"""
    path = ip_config.CACHE_PATH
    try:
        if not path.exists():
            return {}
        mapping = json.loads(path.read_text(encoding="utf-8"))
        info = mapping.get(code) or {}
        return {
            "name": info.get("name") or "",
            "sw1": info.get("sw1"),
            "sw2": info.get("sw2"),
            "sw3": info.get("sw3"),
            "market_cap": info.get("market_cap"),
        }
    except Exception:
        return {}


def touch_security(code: str, market: str, name: str = "", info: dict = None):
    info = info or {}
    with session() as db:
        row = db.get(Security, code)
        if row is None:
            row = Security(code=code, market=market)
            db.add(row)
        row.market = market
        if name:
            row.name = name
        for key in ("sw1", "sw2", "sw3"):
            if info.get(key):
                setattr(row, key, info[key])
        row.updated_at = datetime.datetime.now()
        row.last_viewed_at = datetime.datetime.now()


def recent(limit: int = 10) -> list:
    with session() as db:
        rows = db.execute(
            select(Security)
            .where(Security.last_viewed_at.is_not(None))
            .order_by(Security.last_viewed_at.desc())
            .limit(limit)
        ).scalars().all()
    return [
        {"code": r.code, "market": r.market, "name": r.name,
         "sw1": r.sw1, "sw2": r.sw2,
         "last_viewed_at": r.last_viewed_at.isoformat(timespec="seconds") if r.last_viewed_at else None}
        for r in rows
    ]


def report_files(code: str) -> list:
    base = settings.REPORTS_DIR / code.replace(".HK", "")
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.glob("*.pdf"))
