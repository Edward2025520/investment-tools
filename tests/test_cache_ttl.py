"""缓存 TTL 边界与过期触发刷新。"""

import datetime

from conftest import wait_task


def test_is_stale_boundary():
    from server.services import cache

    now = datetime.datetime.now()
    assert cache.is_stale(now - datetime.timedelta(days=29)) is False
    assert cache.is_stale(now - datetime.timedelta(days=31)) is True
    assert cache.is_stale(None) is True


def test_stale_snapshot_triggers_refresh(client, offline_collectors):
    from server.db import session
    from server.models import Snapshot
    from server.services import cache

    first = client.get("/api/stocks/600519/financial")
    assert first.status_code == 202
    wait_task(client, first.json()["task_id"])

    # 把快照改成 31 天前：应回旧数据 + 后台刷新任务号
    with session() as db:
        snap = db.query(Snapshot).filter_by(code="600519", kind="financial").one()
        snap.fetched_at = datetime.datetime.now() - datetime.timedelta(days=31)

    res = client.get("/api/stocks/600519/financial")
    assert res.status_code == 200
    body = res.json()
    assert body["meta"]["stale"] is True
    assert body["meta"]["refresh"] is not None
    wait_task(client, body["meta"]["refresh"])

    fresh = client.get("/api/stocks/600519/financial")
    assert fresh.json()["meta"]["stale"] is False


def test_params_key():
    from server.services import cache

    assert cache.params_key("financial", 10) == '{"years": 10}'
    assert cache.params_key("quote", 10) == "{}"
    assert cache.params_key("reports", None) == "{}"
