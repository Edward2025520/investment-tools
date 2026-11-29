"""离线 API 测试：首次 202 → 任务完成 → 数据 200。"""

from conftest import wait_task


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_first_fetch_returns_202_then_payload(client, offline_collectors):
    first = client.get("/api/stocks/600519/financial")
    assert first.status_code == 202
    task_id = first.json()["task_id"]

    task = wait_task(client, task_id)
    assert task["status"] == "done", task
    assert task["steps"][0]["kind"] == "financial"

    second = client.get("/api/stocks/600519/financial")
    assert second.status_code == 200
    body = second.json()
    assert body["code"] == "600519"
    assert body["meta"]["source"] == "fixture"
    assert body["meta"]["stale"] is False
    assert body["meta"]["refresh"] is None


def test_unknown_kind_404(client):
    assert client.get("/api/stocks/600519/nothing").status_code == 404


def test_hk_only_financial(client):
    res = client.get("/api/stocks/03690.HK/quality")
    assert res.status_code == 422
    assert res.json()["detail"] == "该市场暂不支持此模块"


def test_reports_listing(client):
    res = client.get("/api/stocks/600519/reports")
    assert res.status_code == 200
    assert isinstance(res.json()["files"], list)


def test_task_404(client):
    assert client.get("/api/tasks/999999").status_code == 404


def test_path_traversal_blocked(client):
    res = client.get("/api/stocks/600519/reports/..%2F..%2Fetc%2Fpasswd")
    assert res.status_code in (400, 404)
