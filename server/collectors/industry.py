"""同行对比（盈利指标）与估值分位（PE/PB），复用 industry_profit 与 valuation。"""

from tools.industry_profit import config as ip_config
from tools.industry_profit.analysis import compute_stats, dupont_compare
from tools.industry_profit.data import (
    build_industry_map,
    fetch_metrics_batch,
    get_industry_members,
    mapping_granularity,
)
from tools.valuation.analysis import describe, percentile_rank
from tools.valuation.data import fetch_quotes

from server import settings

MAX_PEERS = 200


def _industry(code: str, level: int = settings.INDUSTRY_LEVEL):
    mapping = build_industry_map()
    info = mapping.get(code)
    if not info:
        raise ValueError("行业映射中未收录该股票（可能为港股/美股或映射缓存不完整）")
    granularity = mapping_granularity(mapping)
    level = min(level, granularity)
    members = get_industry_members(mapping, info, level)
    return mapping, info, level, members


def collect(code: str, years: int):
    mapping, info, level, members = _industry(code)
    truncated = len(members) > MAX_PEERS
    members = members[:MAX_PEERS]
    if code not in members:
        members.append(code)

    metrics = fetch_metrics_batch(members, years)
    if not metrics:
        raise ValueError("同行指标全部获取失败（网络异常或缓存缺失）")
    stats = compute_stats(metrics, code, mapping)
    dupont = dupont_compare(metrics, code)

    rows = []
    for m in ip_config.METRICS:
        key = m["key"]
        s = stats.get(key) or {}
        rows.append({
            "key": key,
            "label": m["label"],
            "unit": "%",
            "target": s.get("target"),
            "median": s.get("median"),
            "simple": s.get("simple"),
            "trimmed": s.get("trimmed"),
            "weighted": s.get("weighted"),
            "rank": s.get("rank"),
            "pct": s.get("pct"),
            "n": s.get("n", 0),
        })

    payload = {
        "code": code,
        "industry": {
            "level": level,
            "sw1": info.get("sw1"),
            "sw2": info.get("sw2"),
            "sw3": info.get("sw3"),
            "members_total": len(get_industry_members(mapping, info, level)),
            "truncated": truncated,
        },
        "peers": len(metrics),
        "metrics": rows,
        "dupont": dupont,
        "source_detail": {
            "benchmark": "median 为行业典型公司（对极值稳健，主看）；simple 算术均值；trimmed 截尾 10%；weighted 市值加权",
            "rank": "由高到低排名，1 = 行业第一；pct 为百分位（越小越靠前）",
            "dupont": "公司 vs 行业典型公司（用中位数反推因子，保证恒等式成立）",
        },
    }
    return {
        "payload": payload,
        "source": "akshare/同花顺年报 + industry_profit",
        "source_detail": payload["source_detail"],
        "params": {"years": years},
    }


def collect_relative(code: str, years: int):
    mapping, info, level, members = _industry(code)
    ranked = sorted(
        members,
        key=lambda c: -(mapping.get(c, {}).get("market_cap") or 0),
    )[: settings.RELATIVE_PEER_LIMIT]
    if code not in ranked:
        ranked.insert(0, code)

    quotes = fetch_quotes(ranked)
    target = quotes.get(code)
    if not target:
        raise ValueError("目标股票行情获取失败（腾讯行情不可用或代码不在 A 股）")

    pe_vals = [q.get("pe_ttm") for q in quotes.values()]
    pb_vals = [q.get("pb") for q in quotes.values()]
    peers = [
        {
            "code": c,
            "name": q.get("name", ""),
            "price": q.get("price"),
            "pe_ttm": q.get("pe_ttm"),
            "pb": q.get("pb"),
            "market_cap_亿": q.get("market_cap_亿"),
        }
        for c, q in quotes.items()
    ]

    payload = {
        "code": code,
        "industry": {"level": level, "sw1": info.get("sw1"), "sw2": info.get("sw2")},
        "target": {"code": code, **target},
        "pe": {
            "describe": describe([v for v in pe_vals if v]),
            "pct": percentile_rank(pe_vals, target.get("pe_ttm")),
            "n": len([v for v in pe_vals if v]),
        },
        "pb": {
            "describe": describe([v for v in pb_vals if v]),
            "pct": percentile_rank(pb_vals, target.get("pb")),
            "n": len([v for v in pb_vals if v]),
        },
        "peers": peers,
        "source_detail": {
            "quote": "腾讯 qt.gtimg.cn 实时行情；PE 为静态口径",
            "pct": "目标值在同行中的分位（0~100，低=更便宜一侧），只描述不评分",
        },
    }
    return {
        "payload": payload,
        "source": "腾讯行情 + industry_profit 行业映射",
        "source_detail": payload["source_detail"],
        "params": {"years": years},
    }
