"""刷新任务查询。"""

import json

from fastapi import APIRouter, HTTPException

from ..db import session
from ..models import RefreshTask

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("/{task_id}")
def get_task(task_id: int):
    with session() as db:
        task = db.get(RefreshTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {
        "task_id": task.id,
        "code": task.code,
        "kinds": json.loads(task.kinds or "[]"),
        "status": task.status,
        "steps": json.loads(task.steps or "[]"),
        "error": task.error,
        "created_at": task.created_at.isoformat(timespec="seconds") if task.created_at else None,
        "started_at": task.started_at.isoformat(timespec="seconds") if task.started_at else None,
        "finished_at": task.finished_at.isoformat(timespec="seconds") if task.finished_at else None,
    }
