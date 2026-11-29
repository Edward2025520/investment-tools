"""实时行情：腾讯免费接口（valuation.fetch_quotes）。"""

from tools.financial_crawler.utils import normalize_code
from tools.valuation.data import fetch_quotes


def collect(code: str, years=None):
    _, market = normalize_code(code)
    if market != "a":
        raise ValueError("行情仅支持 A 股")
    quote = fetch_quotes([code]).get(code)
    if not quote:
        raise ValueError("行情获取失败（腾讯接口不可用）")
    payload = {
        "code": code,
        "quote": quote,
        "source_detail": {
            "quote": "腾讯 qt.gtimg.cn：现价、总市值（亿元）、PB、PE 静态",
            "unit": "价格元，市值亿元",
        },
    }
    return {
        "payload": payload,
        "source": "腾讯行情",
        "source_detail": payload["source_detail"],
        "params": {},
    }
