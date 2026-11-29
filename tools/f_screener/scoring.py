"""多维综合评分：五维指标 + Beneish M-Score。

纯计算，不联网、不写盘。输入是按年份倒序索引的指标 DataFrame（列名见
config.FIELD_CANDIDATES），输出总分、等级、各维度与逐指标明细，便于解释。
参数全部来自同目录 scoring.json，改权重/锚点不需要动代码。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import pstdev
from typing import Optional

import pandas as pd

CONFIG_PATH = Path(__file__).resolve().parent / "scoring.json"

DIM_ORDER = ["quality", "profitability", "safety", "growth", "fraud"]

_DEFAULTS = {
    "grades": {"A": 80, "B": 65, "C": 50},
    "min_dims": 3,
    "peer": {
        "min_peers": 8,
        "limit": 60,
        "years": 3,
        "percentile_weight": 0.4,
        "metrics": {"roe": "roe", "gross_margin": "gross_margin", "net_margin": "net_margin"},
    },
    "dimensions": {},
}


def load_config(path: Optional[Path] = None) -> dict:
    """读 scoring.json；文件缺失/损坏时返回内置默认（维度为空会导致总分空）。"""
    target = Path(path) if path else CONFIG_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return dict(_DEFAULTS)
    cfg = dict(_DEFAULTS)
    cfg.update({k: v for k, v in raw.items() if k != "dimensions"})
    cfg["dimensions"] = raw.get("dimensions", {})
    return cfg


# ── 取值与派生 ──

def _years(frame: pd.DataFrame) -> list[int]:
    years = []
    for y in frame.index:
        try:
            years.append(int(y))
        except (TypeError, ValueError):
            continue
    return sorted(set(years), reverse=True)


def _get(frame: pd.DataFrame, name: str, year: int) -> Optional[float]:
    if name not in frame.columns:
        return None
    try:
        v = frame.at[year, name]
    except KeyError:
        return None
    if v is None or pd.isna(v):
        return None
    return float(v)


def _avg(frame: pd.DataFrame, name: str, year: int) -> Optional[float]:
    """期初期末均值；缺上一年时退回期末值。"""
    now = _get(frame, name, year)
    if now is None:
        return None
    prev = _get(frame, name, year - 1)
    return now if prev is None else (now + prev) / 2


def _mean(vals: list[float]) -> Optional[float]:
    return sum(vals) / len(vals) if vals else None


def _ratio(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or abs(den) < 1e-12:
        return None
    return num / den


def _clip(v: Optional[float], lo: float = -999.0, hi: float = 9999.0) -> Optional[float]:
    if v is None or math.isnan(v) or math.isinf(v):
        return None
    return round(max(lo, min(hi, v)), 2)


# ── 各维度指标 ──

def _quality(frame: pd.DataFrame, years: list[int]) -> dict:
    out = {}
    r3 = years[:3]

    pairs = [(_get(frame, "归母净利润", y), _get(frame, "经营现金流", y)) for y in r3]
    pairs = [(n, o) for n, o in pairs if n is not None and o is not None]
    ni_sum = sum(n for n, _ in pairs)
    ocf_sum = sum(o for _, o in pairs)
    out["ocf_to_ni"] = _clip(ocf_sum / ni_sum) if len(pairs) >= 2 and ni_sum > 0 else None

    accr = []
    for y in years[:5]:
        ni = _get(frame, "归母净利润", y)
        ocf = _get(frame, "经营现金流", y)
        avg_assets = _avg(frame, "总资产", y)
        if None in (ni, ocf, avg_assets):
            continue
        accr.append((ni - ocf) / avg_assets * 100)
    out["accrual_ratio"] = _clip(_mean(accr)) if len(accr) >= 3 else None

    fcf = []
    for y in years[:5]:
        ocf = _get(frame, "经营现金流", y)
        capex = _get(frame, "资本开支", y)
        if ocf is None or capex is None:
            continue
        fcf.append(ocf - capex)
    out["fcf_positive_years"] = (
        round(sum(1 for v in fcf if v > 0) / len(fcf), 2) if len(fcf) >= 3 else None
    )

    coll = []
    for y in r3:
        recv_cash = _get(frame, "销售收现", y)
        rev = _get(frame, "营业收入", y)
        r = _ratio(recv_cash, rev)
        if r is not None and rev > 0:
            coll.append(r)
    out["cash_collection"] = _clip(_mean(coll)) if coll else None
    return out


def _profitability(frame: pd.DataFrame, years: list[int]) -> dict:
    out = {}
    r3 = years[:3]

    roe, roe_ths, roa, turn = [], [], [], []
    for y in r3:
        ni = _get(frame, "归母净利润", y)
        roe.append(_ratio(ni, _avg(frame, "归母权益", y)))
        roa.append(_ratio(ni, _avg(frame, "总资产", y)))
        turn.append(_ratio(_get(frame, "营业收入", y), _avg(frame, "总资产", y)))
        roe_ths.append(_get(frame, "净资产收益率", y))
    roe_vals = [v * 100 for v in roe if v is not None]
    roa_vals = [v * 100 for v in roa if v is not None]
    turn_vals = [v for v in turn if v is not None]

    out["roe"] = _clip(_mean(roe_vals))
    out["roa"] = _clip(_mean(roa_vals))
    out["gross_margin"] = _clip(_mean([v for v in
                                       (_get(frame, "销售毛利率", y) for y in r3) if v is not None]))
    out["net_margin"] = _clip(_mean([v for v in
                                     (_get(frame, "销售净利率", y) for y in r3) if v is not None]))
    out["asset_turnover"] = _clip(_mean(turn_vals))
    # 行业分位用 THS 同口径的净资产收益率
    out["_peer"] = {"roe": _clip(_mean([v for v in roe_ths if v is not None]))}
    return out


def _safety(frame: pd.DataFrame, years: list[int]) -> dict:
    out = {}
    y0 = years[0]

    debt = _ratio(_get(frame, "负债合计", y0), _get(frame, "总资产", y0))
    if debt is None:
        debt = _ratio(_get(frame, "资产负债率", y0), 100)
    out["debt_ratio"] = _clip(debt * 100 if debt is not None else None)

    st = _get(frame, "短期借款", y0)
    lt = _get(frame, "长期借款", y0)
    cur = _get(frame, "一年内到期负债", y0)
    parts = [v for v in (st, lt, cur) if v is not None]
    interest_debt = sum(parts) if parts and (st is not None or lt is not None) else None

    op = _get(frame, "营业利润", y0)
    dep = _get(frame, "折旧", y0)
    interest = _get(frame, "利息费用", y0) or 0.0
    ebitda = (op + (dep or 0.0) + interest) if op is not None else None

    if interest_debt is None or ebitda is None or ebitda <= 0:
        out["net_debt_ebitda"] = None
    elif interest_debt <= 0.01:
        out["net_debt_ebitda"] = 0.0
    else:
        out["net_debt_ebitda"] = _clip(interest_debt / ebitda)

    pretax = _get(frame, "利润总额", y0)
    if interest and interest > 0.01 and pretax is not None:
        out["interest_coverage"] = _clip((pretax + interest) / interest)
    else:
        # 无利息支出：按无有息负债给满分，值取锚点上限
        out["interest_coverage"] = 30.0

    out["current_ratio"] = _clip(_get(frame, "流动比率", y0))

    cash = (_get(frame, "货币资金", y0) or 0.0) + (_get(frame, "交易性金融资产", y0) or 0.0)
    if st is None:
        out["cash_to_st_debt"] = None
    elif st <= 0.01:
        out["cash_to_st_debt"] = 3.0
    else:
        out["cash_to_st_debt"] = _clip(cash / st)
    return out


def _growth(frame: pd.DataFrame, years: list[int]) -> dict:
    out = {}
    y0 = years[0]
    base = y0 - 3

    out["revenue_cagr"] = _cagr(_get(frame, "营业收入", y0), _get(frame, "营业收入", base), 3)
    out["profit_cagr"] = _cagr(_get(frame, "归母净利润", y0), _get(frame, "归母净利润", base), 3)

    rates = []
    for y in (y0, y0 - 1, y0 - 2):
        now = _get(frame, "营业收入", y)
        prev = _get(frame, "营业收入", y - 1)
        if now is None or prev is None or prev <= 0:
            continue
        rates.append((now / prev - 1) * 100)
    out["revenue_growth_std"] = round(pstdev(rates), 2) if len(rates) >= 3 else None

    gm_now = _get(frame, "销售毛利率", y0)
    gm_base = _get(frame, "销售毛利率", base)
    out["gross_margin_trend"] = round(gm_now - gm_base, 2) if None not in (gm_now, gm_base) else None
    return out


def _cagr(now: Optional[float], base: Optional[float], years: int) -> Optional[float]:
    if now is None or base is None or base <= 0 or now <= 0:
        return None
    return round(((now / base) ** (1.0 / years) - 1) * 100, 2)


def beneish_m(frame: pd.DataFrame) -> Optional[dict]:
    """Beneish M-Score（8 指数）；任一指数字段缺失返回 None。"""
    years = _years(frame)
    if len(years) < 2:
        return None
    t, p = years[0], years[1]

    def g(name, year):
        return _get(frame, name, year)

    recv_t, recv_p = g("应收账款", t), g("应收账款", p)
    rev_t, rev_p = g("营业收入", t), g("营业收入", p)
    gm_t, gm_p = g("销售毛利率", t), g("销售毛利率", p)
    ca_t, ca_p = g("流动资产合计", t), g("流动资产合计", p)
    ppe_t, ppe_p = g("固定资产", t), g("固定资产", p)
    ta_t, ta_p = g("总资产", t), g("总资产", p)
    dep_t, dep_p = g("折旧", t), g("折旧", p)
    sell_t, sell_p = g("销售费用", t), g("销售费用", p)
    adm_t, adm_p = g("管理费用", t), g("管理费用", p)
    liab_t, liab_p = g("负债合计", t), g("负债合计", p)
    ni_t = g("归母净利润", t)
    ocf_t = g("经营现金流", t)

    if None in (recv_t, recv_p, rev_t, rev_p, gm_t, gm_p, ca_t, ca_p, ppe_t, ppe_p,
                ta_t, ta_p, dep_t, dep_p, liab_t, liab_p, ni_t, ocf_t):
        return None
    if 0 in (rev_t, rev_p, gm_t, ta_t, ta_p):
        return None
    sell_t = sell_t or 0.0
    sell_p = sell_p or 0.0
    adm_t = adm_t or 0.0
    adm_p = adm_p or 0.0

    try:
        dsri = (recv_t / rev_t) / (recv_p / rev_p)
        gmi = gm_p / gm_t
        aqi_t = 1 - (ca_t + ppe_t) / ta_t
        aqi_p = 1 - (ca_p + ppe_p) / ta_p
        aqi = aqi_t / aqi_p if aqi_p else None
        sgi = rev_t / rev_p
        dep_rate_t = dep_t / (dep_t + ppe_t) if (dep_t + ppe_t) else None
        dep_rate_p = dep_p / (dep_p + ppe_p) if (dep_p + ppe_p) else None
        depi = dep_rate_p / dep_rate_t if (dep_rate_t and dep_rate_p) else None
        sgai = ((sell_t + adm_t) / rev_t) / ((sell_p + adm_p) / rev_p)
        lvgi = (liab_t / ta_t) / (liab_p / ta_p)
        tata = (ni_t - ocf_t) / ta_t
    except ZeroDivisionError:
        return None

    if None in (aqi, depi):
        return None

    m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi
         + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    return {
        "m": round(m, 3),
        "indices": {k: round(v, 4) for k, v in {
            "DSRI": dsri, "GMI": gmi, "AQI": aqi, "SGI": sgi,
            "DEPI": depi, "SGAI": sgai, "LVGI": lvgi, "TATA": tata,
        }.items()},
        "flag": m > -1.78,
    }


def compute_metrics(frame: pd.DataFrame) -> dict:
    """把指标表换算成各维度原始值（缺失为 None）。"""
    years = _years(frame)
    if not years:
        return {"values": {}, "peer_values": {}, "years": [], "m_score": None, "m_indices": None}
    values = {}
    peer_values = {}
    quality = _quality(frame, years)
    profitability = _profitability(frame, years)
    peer_values = profitability.pop("_peer", {}) or {}
    values.update(quality)
    values.update(profitability)
    values.update(_safety(frame, years))
    values.update(_growth(frame, years))
    m = beneish_m(frame)
    values["m_score"] = m["m"] if m else None
    return {
        "values": values,
        "peer_values": peer_values,
        "years": years,
        "m_score": m["m"] if m else None,
        "m_indices": m["indices"] if m else None,
        "m_flag": m["flag"] if m else None,
    }


# ── 打分 ──

def anchor_score(value: Optional[float], anchors: list) -> Optional[float]:
    """锚点线性插值，0–100。锚点按 x 升序给出，y 可升可降（表达方向）。"""
    if value is None:
        return None
    pts = sorted(anchors, key=lambda p: p[0])
    if value <= pts[0][0]:
        return float(pts[0][1])
    if value >= pts[-1][0]:
        return float(pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= value <= x1:
            if x1 == x0:
                return float(y1)
            return float(y0 + (y1 - y0) * (value - x0) / (x1 - x0))
    return None


def _percentile(value: Optional[float], population: list) -> Optional[float]:
    """value 在 population 中的百分位（0–100，低于全部分布为 0）。"""
    if value is None or not population:
        return None
    below = sum(1 for v in population if v < value)
    equal = sum(1 for v in population if v == value)
    return round((below + 0.5 * equal) / len(population) * 100, 1)


def grade_of(total: Optional[float], grades: dict) -> str:
    if total is None:
        return "数据不足"
    if total >= grades.get("A", 80):
        return "A"
    if total >= grades.get("B", 65):
        return "B"
    if total >= grades.get("C", 50):
        return "C"
    return "D"


def score(metrics: dict, peer: Optional[dict] = None, cfg: Optional[dict] = None) -> dict:
    """多维加权打分。peer 为 peers.load_peer_context 的返回值，可为 None。"""
    conf = cfg or load_config()
    values = metrics.get("values", {})
    peer_values = metrics.get("peer_values", {})
    peer_stats = (peer or {}).get("stats") or {}
    peer_usable = bool(peer and peer.get("available")) and len(peer_stats) > 0

    dims = []
    total_num = 0.0
    total_w = 0.0
    for key in DIM_ORDER:
        d = conf["dimensions"].get(key)
        if not d:
            continue
        items, missing = [], []
        num = 0.0
        wsum = 0.0
        for mkey, mdef in d.get("metrics", {}).items():
            value = values.get(mkey)
            anchors = mdef.get("anchors", [])
            a_score = anchor_score(value, anchors)
            if a_score is None:
                missing.append(mdef.get("label", mkey))
                continue
            pct = None
            src = conf.get("peer", {}).get("metrics", {}).get(mkey)
            if peer_usable and src and src in peer_stats:
                pct = _percentile(peer_values.get(mkey), peer_stats[src])
            pw = conf.get("peer", {}).get("percentile_weight", 0.4) if pct is not None else 0.0
            final = a_score if pct is None else (1 - pw) * a_score + pw * pct
            weight = float(mdef.get("weight", 1.0))
            num += final * weight
            wsum += weight
            items.append({
                "key": mkey,
                "label": mdef.get("label", mkey),
                "value": _clip(value),
                "unit": mdef.get("unit", ""),
                "anchor_score": round(a_score, 2),
                "percentile": pct,
                "score": round(final, 2),
                "weight": weight,
            })
        dim_score = round(num / wsum, 2) if wsum > 0 else None
        dims.append({
            "key": key,
            "label": d.get("label", key),
            "weight": d.get("weight", 0.0),
            "score": dim_score,
            "applied": len(items),
            "total": len(d.get("metrics", {})),
            "missing": missing,
            "items": items,
        })
        if dim_score is not None:
            total_num += dim_score * float(d.get("weight", 0.0))
            total_w += float(d.get("weight", 0.0))

    usable = sum(1 for d in dims if d["score"] is not None)
    total = round(total_num / total_w, 2) if total_w > 0 and usable >= conf.get("min_dims", 3) else None
    return {
        "total": total,
        "grade": grade_of(total, conf.get("grades", {})),
        "usable_dims": usable,
        "dims": dims,
        "m_score": metrics.get("m_score"),
        "m_indices": metrics.get("m_indices"),
        "m_flag": metrics.get("m_flag"),
        "peer": {
            "available": peer_usable,
            "reason": (peer or {}).get("reason", ""),
            "industry": (peer or {}).get("industry"),
            "quotes": (peer or {}).get("quotes"),
        },
        "meta": {
            "years": metrics.get("years", []),
            "config_version": conf.get("version"),
        },
    }


def evaluate(frame: pd.DataFrame, peer: Optional[dict] = None,
             cfg: Optional[dict] = None) -> dict:
    """指标表一次性算到底：原始值 + 评分结果。"""
    metrics = compute_metrics(frame)
    result = score(metrics, peer=peer, cfg=cfg)
    result["values"] = metrics.get("values", {})
    return result
