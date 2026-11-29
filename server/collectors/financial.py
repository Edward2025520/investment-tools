"""财务趋势：复用 financial_crawler.fetch_all 的四张规范化年报表。"""

import math

from tools.financial_crawler import akshare_client as akc
from tools.financial_crawler.utils import normalize_code

# (key, 展示名, 单位, 表名, 列名候选)
SERIES = [
    ("revenue", "营业收入", "亿元", "profit", ("营业收入", "营业总收入")),
    ("net_profit_parent", "归母净利润", "亿元", "profit", ("归母净利润", "归属于母公司股东的净利润")),
    ("net_profit", "净利润", "亿元", "profit", ("净利润",)),
    ("assets", "总资产", "亿元", "balance", ("总资产", "资产合计")),
    ("liabilities", "总负债", "亿元", "balance", ("总负债", "负债合计")),
    ("equity", "股东权益", "亿元", "balance", ("股东权益", "所有者权益合计")),
    ("ocf", "经营现金流", "亿元", "cashflow", ("经营现金流", "经营活动产生的现金流量净额")),
    ("gross_margin", "毛利率", "%", "indicators", ("毛利率", "销售毛利率")),
    ("net_margin", "净利率", "%", "indicators", ("净利率", "销售净利率")),
    ("roe", "ROE", "%", "indicators", ("ROE", "净资产收益率")),
]


def _pick(df, names):
    if df is None or df.empty:
        return None
    for name in names:
        if name in df.columns:
            return df[name]
    return None


def _num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(f) else round(f, 2)


def collect(code: str, years: int):
    _, market = normalize_code(code)
    tables = akc.fetch_all(code, years=years)
    frames = {k: v for k, v in tables.items() if v is not None and not v.empty}
    if not frames:
        raise ValueError("未获取到有效财务数据（网络异常或该股无年报）")

    labels = sorted({int(y) for df in frames.values() for y in df.index})
    metrics = []
    for key, label, unit, table, aliases in SERIES:
        series = _pick(frames.get(table), aliases)
        values = [_num(series.get(y)) if series is not None else None for y in labels]
        metrics.append({"key": key, "label": label, "unit": unit, "values": values})

    raw = {}
    for name, df in frames.items():
        cols = [str(c) for c in df.columns]
        rows = []
        for year, row in df.iterrows():
            rows.append([int(year)] + [_num(row[c]) for c in df.columns])
        raw[name] = {"columns": ["年份"] + cols, "rows": rows}

    payload = {
        "code": code,
        "market": market,
        "years": labels,
        "metrics": metrics,
        "tables": raw,
        "source_detail": {
            "tables": "同花顺四张原始年报表（akshare）",
            "unit": "金额单位亿元，比率单位 %",
            "note": "归母净利润取利润表口径，与 F-Score 的“净利润”口径不同",
        },
    }
    return {
        "payload": payload,
        "source": "akshare/同花顺",
        "source_detail": payload["source_detail"],
        "params": {"years": years},
    }
