"""需要联网的测试：默认被 pytest.ini 的 -m "not live" 过滤掉。"""

import pytest

pytestmark = pytest.mark.live


def test_quote_live():
    from server import collectors

    res = collectors.collect("quote", "600519", None)
    quote = res["payload"]["quote"]
    assert quote["price"] > 0
    assert quote["market_cap_亿"] > 0


def test_financial_live(client):
    from conftest import wait_task

    first = client.get("/api/stocks/600519/financial")
    assert first.status_code in (200, 202)
    if first.status_code == 202:
        assert wait_task(client, first.json()["task_id"], timeout=180)["status"] == "done"
    body = client.get("/api/stocks/600519/financial").json()
    assert body["years"], "财务序列为空"
