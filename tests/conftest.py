"""pytest 公共夹具：临时数据库、离线采集器替身。"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture()
def client(tmp_path):
    from server.app import create_app

    app = create_app(tmp_path / "test.sqlite3")
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def fixture_financial():
    path = FIXTURES / "financial_600519.json"
    if not path.exists():
        pytest.skip("缺少 tests/fixtures/financial_600519.json")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture()
def offline_collectors(monkeypatch, fixture_financial):
    """把 financial 采集替换成 fixture，其余保持不动（测试不联网）。"""
    from server import collectors

    def fake_collect(code, years):
        return {
            "payload": dict(fixture_financial, code=code),
            "source": "fixture",
            "source_detail": {"note": "测试夹具"},
            "params": {"years": years},
        }

    monkeypatch.setitem(collectors.REGISTRY, "financial",
                        {"fn": fake_collect, "years": 10})
    return collectors


def wait_task(client, task_id: int, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        body = res.json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"任务 {task_id} 超时未完成")
