"""年报 PDF 清单：只列 data/reports/{code}/ 下已有文件，不触发爬取。"""

import datetime

from tools.financial_crawler.utils import normalize_code

from server import settings


def _dir_name(code: str) -> str:
    plain, _ = normalize_code(code)
    return plain.replace(".HK", "")


def collect(code: str, years=None):
    base = settings.REPORTS_DIR / _dir_name(code)
    files = []
    if base.is_dir():
        for p in sorted(base.glob("*.pdf")):
            st = p.stat()
            files.append({
                "name": p.name,
                "size": st.st_size,
                "modified": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            })
    payload = {
        "code": code,
        "dir": f"data/reports/{_dir_name(code)}",
        "files": files,
        "source_detail": {
            "note": "网页只列出并下载已存在文件；下载请用 tools/stock_reports/fetch_reports.py",
        },
    }
    return {
        "payload": payload,
        "source": "本地文件",
        "source_detail": payload["source_detail"],
        "params": {},
    }
