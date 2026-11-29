"""FastAPI 应用入口：装配路由、初始化数据库、托管前端构建产物。"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from tools.common.console import ensure_console

from server import db, settings
from server.api import reports as reports_api
from server.api import stocks, tasks

FALLBACK_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>前端未构建</title></head>
<body style="font-family:system-ui;max-width:720px;margin:60px auto;line-height:1.7">
<h2>前端尚未构建</h2>
<p>后端已启动，但 <code>web/dist</code> 不存在。执行：</p>
<pre>cd web
npm install
npm run build</pre>
<p>开发模式：<code>npm run dev</code>（Vite 代理 /api 到 127.0.0.1:8000）。</p>
<p>API 文档：<a href="/docs">/docs</a>；健康检查：<a href="/api/health">/api/health</a>。</p>
</body></html>"""


def create_app(db_path=None) -> FastAPI:
    ensure_console()
    db.configure(db_path)
    db.init_db()

    app = FastAPI(
        title="Investment Tools 本地分析平台",
        description="单机版股票分析：财务趋势、盈利质量、F-Score、同行对比、年报下载。",
        version="0.1.0",
    )
    app.include_router(reports_api.router)
    app.include_router(stocks.router)
    app.include_router(tasks.router)

    @app.get("/api/health")
    def health():
        return {"ok": True, "db": str(db.engine().url), "web_built": settings.WEB_DIST.is_dir()}

    if settings.WEB_DIST.is_dir():
        app.mount("/", StaticFiles(directory=settings.WEB_DIST, html=True), name="web")
    else:
        @app.get("/")
        def index():
            return HTMLResponse(FALLBACK_HTML)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.HOST, port=settings.PORT)
