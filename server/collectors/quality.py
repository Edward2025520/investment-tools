"""盈利质量与 DCF：复用 valuation 工具的 annual_frame / quality_frame / equity_per_share。"""

from tools.valuation import analysis, config
from tools.valuation.data import annual_frame, fetch_quotes

from server import settings


def _frame(code: str):
    frame = annual_frame(code)
    if frame is None or "归母净利" not in frame.columns or frame["归母净利"].isna().all():
        raise ValueError("财务数据获取失败（网络异常或该股无有效年报科目）")
    return frame


def collect(code: str, years: int):
    frame = _frame(code)
    res = analysis.quality_frame(frame, years)
    payload = {
        "code": code,
        **res,
        "source_detail": {
            "rows": "valuation/quality_frame：归母净利、扣非净利、OCF、资本开支（亿元）",
            "cash_content": "ΣOCF / Σ归母净利（跨年报期），分母<=0 时无意义",
            "note": "扣非差 = 归母净利 - 扣非净利；FCF 为经营近似（OCF-资本开支）",
        },
    }
    return {
        "payload": payload,
        "source": "akshare/同花顺年报 + valuation",
        "source_detail": payload["source_detail"],
        "params": {"years": years},
    }


def collect_intrinsic(code: str, years=None, wacc: float = settings.WACC,
                      growth: float = settings.GROWTH,
                      term_g: float = settings.TERMINAL_G):
    years = int(years or settings.INTRINSIC_YEARS)
    frame = _frame(code)
    quote = fetch_quotes([code]).get(code) or {}
    res = analysis.equity_per_share(frame, quote, wacc, growth, term_g, years)
    payload = {
        "code": code,
        "assumptions": {
            "wacc": wacc,
            "growth": growth,
            "terminal_g": term_g,
            "years": years,
            "note": f"默认假设来自 tools/valuation/config.py：WACC={config.WACC}、显性增速={config.GROWTH}、永续={config.TERMINAL_G}",
        },
        **res,
    }
    return {
        "payload": payload,
        "source": "akshare/同花顺年报 + 腾讯行情 + valuation DCF",
        "source_detail": {
            "dcf": "两阶段现金流折现：FCF0 取最近一个 OCF-资本开支>0 的年",
            "quote": "腾讯 qt.gtimg.cn 实时行情（总市值/现价换算股本）",
            "grid": "WACC×永续增速敏感性网格（每股），非预测",
        },
        "params": {"years": years, "wacc": wacc, "growth": growth, "term_g": term_g},
    }
