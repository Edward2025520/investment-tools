"""股票接口：查询、概览、各分析模块、首次采集 202。"""

import datetime
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from tools.financial_crawler.utils import normalize_code
from tools.valuation.data import fetch_quotes

from .. import collectors, settings
from ..collectors import quality as quality_collector
from ..schemas import IntrinsicCalcIn, RefreshIn
from ..services import aggregate, cache, refresh

router = APIRouter(prefix="/api/stocks", tags=["stocks"])

_KINDS = ("financial", "quality", "fscore", "industry", "relative", "intrinsic")
_YEARS = {
    "financial": settings.FINANCIAL_YEARS,
    "quality": settings.QUALITY_YEARS,
    "fscore": settings.FSCORE_YEARS,
    "industry": settings.INDUSTRY_YEARS,
    "relative": settings.RELATIVE_YEARS,
    "intrinsic": settings.INTRINSIC_YEARS,
}


def _normalize(code: str):
    try:
        plain, market = normalize_code(code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return plain, market


def _respond(code: str, kind: str, years: int):
    key = cache.params_key(kind, years)
    snap = cache.get(code, kind, key)

    if snap is not None and snap.payload:
        stale = cache.is_stale(snap.fetched_at)
        task_id = refresh.submit(code, [kind], years) if stale else None
        body = cache.body_of(snap)
        body["meta"] = aggregate.meta_dict(snap, task_id)
        return JSONResponse(body)

    if snap is not None and snap.error:
        raise HTTPException(
            status_code=503,
            detail={"message": snap.error, "meta": aggregate.meta_dict(snap)},
        )

    task_id = refresh.submit(code, [kind], years)
    return JSONResponse(
        status_code=202,
        content={
            "status": "collecting",
            "task_id": task_id,
            "code": code,
            "kind": kind,
            "message": "首次采集进行中（约 30 秒至 5 分钟），请轮询 /api/tasks/{task_id}",
        },
    )


@router.get("/lookup")
def lookup(q: str = ""):
    """按代码或名称查股票；名称检索只查本地行业映射缓存。"""
    query = (q or "").strip()
    if not query:
        return {"items": []}

    if query.isdigit() and len(query) == 6:
        plain, market = _normalize(query)
        info = aggregate.industry_info(plain)
        return {"items": [{"code": plain, "market": market, "name": info.get("name", ""),
                           "sw1": info.get("sw1"), "sw2": info.get("sw2")}]}

    items = []
    path = None
    try:
        from tools.industry_profit import config as ip_config

        path = ip_config.CACHE_PATH
    except ImportError:
        path = None
    if path is not None and path.exists():
        mapping = json.loads(path.read_text(encoding="utf-8"))
        for code, info in mapping.items():
            name = info.get("name") or ""
            if query in name or query == code:
                items.append({"code": code, "market": "a", "name": name,
                              "sw1": info.get("sw1"), "sw2": info.get("sw2")})
            if len(items) >= 10:
                break
    return {"items": items}


@router.get("/recent")
def recent(limit: int = Query(default=10, ge=1, le=50)):
    return {"items": aggregate.recent(limit)}


@router.get("/{code}/overview")
def overview(code: str):
    plain, market = _normalize(code)
    if market == "hk" or market == "us":
        quote = None
    else:
        try:
            quote = fetch_quotes([plain]).get(plain)
        except Exception:
            quote = None

    info = aggregate.industry_info(plain)
    name = info.get("name") or (quote or {}).get("name") or ""
    files = aggregate.report_files(plain)
    aggregate.touch_security(plain, market, name, info)

    return {
        "code": plain,
        "market": market,
        "name": name,
        "industry": {k: info.get(k) for k in ("sw1", "sw2", "sw3")},
        "quote": quote,
        "reports_count": len(files),
        "supported_kinds": ["financial"] if market != "a" else list(_KINDS),
        "meta": {
            "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "stale": False,
            "stale_after_days": 0,
            "source": "腾讯行情 + 本地行业映射缓存" if market == "a" else "本地行业映射缓存",
            "source_detail": {"quote": "腾讯 qt.gtimg.cn 实时；失败时 quote 为 null"},
            "refresh": None,
            "quote_stale": quote is None,
        },
    }


@router.get("/{code}/reports")
def list_reports(code: str):
    plain, market = _normalize(code)
    res = collectors.collect("reports", plain, None)
    payload = res["payload"]
    payload["meta"] = {
        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "stale": False,
        "stale_after_days": 0,
        "source": "本地文件",
        "source_detail": res["source_detail"],
        "refresh": None,
        "quote_stale": False,
    }
    return payload


@router.get("/{code}/{kind}")
def get_module(code: str, kind: str,
               years: Optional[int] = Query(default=None, ge=1, le=20)):
    if kind not in _KINDS:
        raise HTTPException(status_code=404, detail=f"未知模块: {kind}")
    plain, market = _normalize(code)
    if market != "a" and kind != "financial":
        return JSONResponse(
            status_code=422,
            content={"detail": "该市场暂不支持此模块",
                     "unsupported": [k for k in _KINDS if k != "financial"]},
        )
    return _respond(plain, kind, years or _YEARS[kind])


@router.post("/{code}/intrinsic/calc")
def intrinsic_calc(code: str, body: IntrinsicCalcIn):
    """手动重算 DCF（覆盖默认参数结果）。"""
    plain, _ = _normalize(code)
    years = body.years or settings.INTRINSIC_YEARS
    if body.terminal_g >= body.wacc:
        raise HTTPException(status_code=400, detail="永续增速须小于折现率，否则终值无意义")

    res = quality_collector.collect_intrinsic(
        plain, years, body.wacc, body.growth, body.terminal_g
    )
    snap = cache.put(plain, "intrinsic", cache.params_key("intrinsic", years),
                     res["payload"], res.get("source", ""), res.get("source_detail"))
    payload = res["payload"]
    payload["meta"] = aggregate.meta_dict(snap)
    return payload


@router.post("/{code}/refresh")
def refresh_stock(code: str, body: RefreshIn):
    plain, market = _normalize(code)
    kinds = [k for k in (body.kinds or settings.KINDS) if k in settings.KINDS]
    if market != "a":
        kinds = [k for k in kinds if k == "financial"]
    if not kinds:
        raise HTTPException(status_code=400, detail="没有可刷新的模块")
    task_id = refresh.submit(plain, kinds, body.years)
    return {"task_id": task_id, "code": plain, "kinds": kinds,
            "message": "已提交，轮询 /api/tasks/{task_id}"}
