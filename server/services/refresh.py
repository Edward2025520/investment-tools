"""后台刷新任务：单 code 去重，逐步采集，单步失败不中断。"""

import datetime
import json
import threading
from concurrent.futures import ThreadPoolExecutor

from .. import collectors, settings
from ..db import session
from ..models import RefreshTask
from . import cache

_executor = ThreadPoolExecutor(max_workers=settings.MAX_WORKERS)
_lock = threading.Lock()
_active: dict[str, int] = {}


def _now():
    return datetime.datetime.now()


def _update(task_id: int, **fields):
    with session() as db:
        task = db.get(RefreshTask, task_id)
        if task is None:
            return
        for key, value in fields.items():
            setattr(task, key, value)


def active_task(code: str):
    with _lock:
        return _active.get(code)


def submit(code: str, kinds=None, years=None) -> int:
    """登记并调度一次刷新；同 code 已有任务时直接复用。"""
    kinds = list(kinds or settings.KINDS)
    with _lock:
        running = _active.get(code)
        if running:
            return running
        with session() as db:
            task = RefreshTask(code=code, kinds=json.dumps(kinds), status="pending", steps="[]")
            db.add(task)
            db.flush()
            task_id = task.id
        _active[code] = task_id

    _executor.submit(_run, task_id, code, kinds, years)
    return task_id


def _run(task_id: int, code: str, kinds: list, years):
    steps: list = []
    first_error = None
    try:
        _update(task_id, status="running", started_at=_now())
        for kind in kinds:
            try:
                res = collectors.collect(kind, code, years)
                cache.put(code, kind, cache.params_key(kind, years), res["payload"],
                          res.get("source", ""), res.get("source_detail"))
                steps.append({"kind": kind, "status": "done"})
            except Exception as exc:  # 单步失败记录后继续
                steps.append({"kind": kind, "status": "failed",
                              "error": f"{type(exc).__name__}: {exc}"})
                if first_error is None:
                    first_error = f"{kind}: {type(exc).__name__}: {exc}"
            _update(task_id, steps=json.dumps(steps, ensure_ascii=False))
        _update(task_id, status="failed" if first_error else "done",
                finished_at=_now(), error=first_error)
    except Exception as exc:
        _update(task_id, status="failed", finished_at=_now(),
                error=f"{type(exc).__name__}: {exc}",
                steps=json.dumps(steps, ensure_ascii=False))
    finally:
        with _lock:
            _active.pop(code, None)
