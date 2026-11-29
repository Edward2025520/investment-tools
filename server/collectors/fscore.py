"""F-Score + 多维综合评分：复用 f_screener.score_stock。"""

from tools.f_screener.cli import score_stock
from tools.f_screener.f_score import SCORE_ITEMS
from tools.f_screener.financial import detect_financial

SD = {
    "score": "Piotroski F-Score 9 项，按年报逐年判定后汇总",
    "composite": "综合分：盈利质量/盈利能力/财务安全/成长性/盈余操纵 5 维加权，"
                 "指标按锚点阈值打分，ROE 等叠加申万二级行业分位；估值单独展示不计分",
    "cmp": "今年/去年对比：营收、净利润、毛利率、ROA、经营现金流（亿元/%）",
    "skip": "金融股（银行/保险/证券等）命中关键词时跳过评分",
}


def collect(code: str, years: int):
    is_fin, reason = detect_financial(code)
    if is_fin:
        payload = {
            "code": code,
            "applicable": False,
            "reason": f"金融类不适用（{reason}）",
            "item_labels": SCORE_ITEMS,
            "items": [],
            "source_detail": {**SD, "skip": f"金融类不适用：{reason}"},
        }
        return {
            "payload": payload,
            "source": "f_screener 金融股过滤",
            "source_detail": payload["source_detail"],
            "params": {"years": years},
        }

    res = score_stock(code, years)
    if res.get("error") and not res.get("items"):
        raise ValueError(res["error"])
    payload = {
        "code": res.get("code", code),
        "name": res.get("name", ""),
        "industry": res.get("industry", ""),
        "years": res.get("years", 0),
        "applicable": True,
        "total": res.get("total"),
        "applied": res.get("applied"),
        "item_labels": SCORE_ITEMS,
        "items": res.get("items", []),
        "cmp": res.get("cmp", {}),
        "composite": res.get("composite"),
        "source_detail": SD,
    }
    return {
        "payload": payload,
        "source": "akshare/同花顺年报 + f_screener",
        "source_detail": SD,
        "params": {"years": years},
    }
