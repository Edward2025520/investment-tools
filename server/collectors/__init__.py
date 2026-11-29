"""采集器注册表与公共工具。

每个采集器签名统一为 collect(code, years) -> dict，返回
{"payload": ..., "source": str, "source_detail": dict, "params": dict}
"""

import datetime
import math
import sys
from pathlib import Path

# 保证 server 包在任意 cwd 下都能 import tools
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from server import settings  # noqa: E402

from . import financial, fscore, industry, quality, quotes, reports  # noqa: E402


def _default_years():
    return settings.FINANCIAL_YEARS


REGISTRY = {
    "financial": {"fn": financial.collect, "years": settings.FINANCIAL_YEARS},
    "quality": {"fn": quality.collect, "years": settings.QUALITY_YEARS},
    "intrinsic": {"fn": quality.collect_intrinsic, "years": settings.INTRINSIC_YEARS},
    "fscore": {"fn": fscore.collect, "years": settings.FSCORE_YEARS},
    "industry": {"fn": industry.collect, "years": settings.INDUSTRY_YEARS},
    "relative": {"fn": industry.collect_relative, "years": settings.RELATIVE_YEARS},
    "quote": {"fn": quotes.collect, "years": None},
    "reports": {"fn": reports.collect, "years": None},
}


def collect(kind: str, code: str, years=None) -> dict:
    spec = REGISTRY.get(kind)
    if spec is None:
        raise ValueError(f"未知模块: {kind}")
    y = years if years is not None else spec["years"]
    if y is None:
        return spec["fn"](code, None)
    return spec["fn"](code, int(y))


def sanitize(obj):
    """把 numpy/pandas 标量、NaN/inf、datetime 转成可 JSON 序列化的值。"""
    if isinstance(obj, dict):
        return {str(k): sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [sanitize(v) for v in obj]
    if isinstance(obj, datetime.datetime):
        return obj.isoformat(timespec="seconds")
    if obj is None:
        return None
    item = getattr(obj, "item", None)
    if callable(item) and type(obj).__module__ in ("numpy", "pandas"):
        obj = item()
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, (int, str, bool)):
        return obj
    return None if obj != obj else obj  # pd.NaT/NaN
