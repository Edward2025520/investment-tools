"""快照读写与 TTL 判定。"""

import datetime
import json

from sqlalchemy import select

from .. import settings
from ..db import session
from ..models import Snapshot

NO_YEARS_KINDS = {"quote", "reports"}


def params_key(kind: str, years=None) -> str:
    if kind in NO_YEARS_KINDS or not years:
        return "{}"
    return json.dumps({"years": int(years)}, sort_keys=True)


def is_stale(fetched_at, days=None) -> bool:
    days = settings.TTL_DAYS if days is None else days
    if fetched_at is None:
        return True
    return datetime.datetime.now() - fetched_at >= datetime.timedelta(days=days)


def get(code: str, kind: str, params: str = "{}"):
    with session() as db:
        return db.execute(
            select(Snapshot).where(
                Snapshot.code == code,
                Snapshot.kind == kind,
                Snapshot.params == params,
            )
        ).scalar_one_or_none()


def put(code: str, kind: str, params: str, payload, source: str = "",
        source_detail=None, error: str = None):
    from ..collectors import sanitize

    with session() as db:
        snap = db.execute(
            select(Snapshot).where(
                Snapshot.code == code,
                Snapshot.kind == kind,
                Snapshot.params == params,
            )
        ).scalar_one_or_none()
        if snap is None:
            snap = Snapshot(code=code, kind=kind, params=params)
            db.add(snap)
        snap.fetched_at = datetime.datetime.now()
        snap.payload = json.dumps(sanitize(payload), ensure_ascii=False) if payload is not None else None
        snap.source = source or ""
        snap.source_detail = json.dumps(sanitize(source_detail or {}), ensure_ascii=False)
        snap.error = error
        db.flush()
    return snap


def body_of(snap) -> dict:
    return json.loads(snap.payload) if snap and snap.payload else {}
