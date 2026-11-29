"""年报 PDF 下载（只读本地 data/reports/{code}/）。"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from tools.financial_crawler.utils import normalize_code

from .. import settings

router = APIRouter(prefix="/api/stocks", tags=["reports"])


@router.get("/{code}/reports/{filename}")
def download(code: str, filename: str):
    plain, _ = normalize_code(code)
    base = (settings.REPORTS_DIR / plain.replace(".HK", "")).resolve()
    name = Path(filename).name
    if name != filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = (base / name).resolve()
    if base not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path, media_type="application/pdf", filename=name)
