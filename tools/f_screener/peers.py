"""同行上下文：申万行业成分 + 同行财务指标 + 实时行情。

用于综合评分里的「行业分位」。复用 industry_profit 的行业映射与指标缓存、
valuation 的腾讯批量行情，不新增数据源。
任何一步失败都返回 available=False，评分自动退化为纯阈值，不阻塞主流程。
"""

from __future__ import annotations

import threading
from typing import Optional

from tools.f_screener import scoring
from tools.industry_profit import data as ip_data
from tools.valuation.data import fetch_quotes

_LOCK = threading.Lock()
_MAPPING: Optional[dict] = None
_STATS: dict = {}          # (industry_value, level, years) -> [stats dict]
_QUOTE_MAX = 60            # 行情一次最多带的同行数


def _industry_map() -> dict:
    global _MAPPING
    with _LOCK:
        if _MAPPING is None:
            _MAPPING = ip_data.build_industry_map()
        return _MAPPING


def _peer_stats(members: list[str], level: int, industry_value: str,
                years: int) -> list[dict]:
    key = (industry_value, level, years)
    with _LOCK:
        cached = _STATS.get(key)
    if cached is not None:
        return cached
    stats = ip_data.fetch_metrics_batch(members, years=years)
    rows = [stats[c] for c in members if c in stats]
    with _LOCK:
        _STATS[key] = rows
    return rows


def _median(vals: list[float]) -> Optional[float]:
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    return round(vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2, 2)


def _quote_block(code: str, peers: list[str]) -> dict:
    try:
        data = fetch_quotes([code] + peers[:_QUOTE_MAX])
    except Exception:
        return {"available": False, "reason": "行情获取失败"}
    me = data.get(code) or {}
    pe_list = [q.get("pe_ttm") for q in data.values() if q.get("pe_ttm")]
    pb_list = [q.get("pb") for q in data.values() if q.get("pb")]
    return {
        "available": bool(me),
        "pe": me.get("pe_ttm"),
        "pb": me.get("pb"),
        "pe_median": _median(pe_list),
        "pb_median": _median(pb_list),
        "pe_pct": scoring._percentile(me.get("pe_ttm"), pe_list) if me.get("pe_ttm") else None,
        "pb_pct": scoring._percentile(me.get("pb"), pb_list) if me.get("pb") else None,
        "n": len(data),
    }


def load_peer_context(code: str, years: Optional[int] = None,
                      limit: Optional[int] = None) -> dict:
    """取同行上下文；失败只返回 available=False + reason。"""
    cfg = scoring.load_config()
    peer_cfg = cfg.get("peer", {})
    years = years or int(peer_cfg.get("years", 3))
    limit = limit or int(peer_cfg.get("limit", 60))
    min_peers = int(peer_cfg.get("min_peers", 8))

    try:
        mapping = _industry_map()
    except Exception as e:
        return {"available": False, "reason": f"行业映射不可用：{e}"}

    target = mapping.get(code)
    if not target:
        return {"available": False, "reason": "无申万行业映射"}

    try:
        level = min(2, ip_data.mapping_granularity(mapping))
    except Exception:
        level = 1
    col = {1: "sw1", 2: "sw2", 3: "sw3"}[level]
    industry_value = target.get(col) or ""

    members = ip_data.get_industry_members(mapping, target, level)
    peers = [c for c in members if c != code]
    peers.sort(key=lambda c: (mapping.get(c) or {}).get("market_cap") or 0, reverse=True)
    peers = peers[:limit]

    industry = {
        "sw1": target.get("sw1"),
        "sw2": target.get("sw2"),
        "level": level,
        "level_name": {1: "申万一级", 2: "申万二级", 3: "申万三级"}[level],
        "members_total": len(members),
        "used": len(peers),
    }
    if len(peers) < min_peers:
        return {
            "available": False,
            "reason": f"同行样本不足（{len(peers)} < {min_peers}）",
            "industry": industry,
        }

    # 按指标维度整理同行分布：{roe: [...], gross_margin: [...]}...
    try:
        rows = _peer_stats(peers, level, industry_value, years)
    except Exception as e:
        return {"available": False, "reason": f"同行指标获取失败：{e}", "industry": industry}
    rows = [r for r in rows if r]
    if len(rows) < min_peers:
        return {
            "available": False,
            "reason": f"同行指标可用样本不足（{len(rows)} < {min_peers}）",
            "industry": industry,
        }

    stats = {
        "roe": [r.get("roe") for r in rows if r.get("roe") is not None],
        "gross_margin": [r.get("gross_margin") for r in rows if r.get("gross_margin") is not None],
        "net_margin": [r.get("net_margin") for r in rows if r.get("net_margin") is not None],
        "roa": [r.get("roa") for r in rows if r.get("roa") is not None],
    }
    return {
        "available": True,
        "reason": "",
        "industry": industry,
        "stats": stats,
        "quotes": _quote_block(code, peers),
    }
