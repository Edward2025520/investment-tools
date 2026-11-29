"""平台配置：路径、TTL 与各模块默认参数。"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "app.sqlite3"
REPORTS_DIR = DATA_DIR / "reports"
WEB_DIST = PROJECT_ROOT / "web" / "dist"

# 财报类快照有效期（天）；行情不缓存，每次实时拉
TTL_DAYS = 30

# 各模块默认年限（与对应 CLI 默认值一致）
FINANCIAL_YEARS = 10
QUALITY_YEARS = 8
FSCORE_YEARS = 8
INDUSTRY_YEARS = 3
INTRINSIC_YEARS = 10
RELATIVE_YEARS = 3

# 估值默认假设（tools/valuation/config.py:20）
WACC = 0.10
GROWTH = 0.03
TERMINAL_G = 0.02

INDUSTRY_LEVEL = 2
RELATIVE_PEER_LIMIT = 30

MAX_WORKERS = 2
HOST = "127.0.0.1"
PORT = 8000

KINDS = ("financial", "quality", "fscore", "industry", "relative", "intrinsic", "quote")
A_ONLY_KINDS = ("financial", "quality", "fscore", "industry", "relative", "intrinsic", "quote")
