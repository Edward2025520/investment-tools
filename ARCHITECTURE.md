# 架构说明

本文档描述 `investment-tools` 的代码结构与扩展规则。目标不是解释每个函数，而是回答三个问题：改动该落在哪一层、数据和状态怎么流动、新增功能要动哪几个文件。

## 1. 定位与边界

一套代码、两个入口：

| 入口 | 位置 | 产物 |
|---|---|---|
| 命令行工具 | `tools/` | CSV、PNG、DOCX、PDF，写入 `data/` |
| 本机网页平台 | `server/` + `web/` | JSON 快照存入 `data/app.sqlite3`，页面渲染图表 |

硬性边界：

- 数据源只有 `tools/`。平台不新增爬虫，也不复制计算逻辑，只做「调用 + 缓存 + 展示」。
- 单用户、单机。服务只绑 `127.0.0.1`，没有鉴权、没有多租户、没有公网部署考虑。
- `tools/` 可以独立运行，不依赖 `server/`；删掉 `server/` 与 `web/` 后所有 CLI 照常工作。

## 2. 目录结构

```text
investment-tools/
├── tools/                     # 六个独立 CLI，唯一的数据与计算来源
│   ├── common/console.py      # 控制台编码兜底（GBK 不崩）
│   ├── stock_reports/         # 年报 PDF 下载、DOCX 提取
│   ├── financial_crawler/     # 财报三表 + 指标
│   ├── f_screener/            # 9 项 F-Score
│   ├── industry_profit/       # 申万行业映射、同行对比、杜邦
│   ├── valuation/             # 盈利质量、DCF、同行相对估值
│   └── screen_csi500/         # 中证500 三层批量筛选
├── server/                    # FastAPI 后端
│   ├── settings.py            # 全部可调常量（见第 10 节）
│   ├── db.py                  # SQLite 引擎、会话工厂
│   ├── models.py              # 三张表
│   ├── schemas.py             # 请求体模型
│   ├── app.py                 # 装配：路由、建库、托管前端
│   ├── collectors/            # 每个模块一个采集器，唯一 import tools 的地方
│   ├── services/              # 缓存、后台刷新、聚合工具（不依赖 FastAPI）
│   └── api/                   # HTTP 层：参数校验、状态码、响应组装
├── web/                       # Vue 3 + Vite + ECharts
│   ├── vite.config.js         # 开发模式把 /api 代理到 8000
│   └── src/
│       ├── api.js             # 唯一 HTTP 封装 + pollTask
│       ├── router.js          # 两条路由
│       ├── views/             # Home、StockDetail
│       └── components/        # 各分析模块的展示组件
├── tests/                     # pytest；fixtures 为真实响应的裁剪快照
└── data/                      # 运行产物，gitignore
```

## 3. 分层与依赖方向

```text
web (fetch) → api/ → services/ → collectors/ → tools/
```

规则：

1. `collectors/` 只做两件事：调 `tools` 的函数、把结果整理成可序列化 payload。不碰数据库、不碰 HTTP、不读环境变量。
2. `api/` 只做参数校验、状态码决策、拼 `meta`；不写采集逻辑。例外只有两个文件：`api/stocks.py` 直接用了 `tools.financial_crawler.utils.normalize_code`（代码归一）和 `tools.valuation.data.fetch_quotes`（概览页实时行情），`api/reports.py` 用了 `normalize_code`。这几个都是无副作用的轻量函数，计算逻辑仍不在 api 层。
3. `services/` 不 import FastAPI，可被测试或脚本直接调用。
4. 反向依赖禁止：`tools/` 不知道 `server/` 存在，`services/` 不 import `api/`。

`import tools` 能成立，靠两处把仓库根插入 `sys.path`：`server/__init__.py` 与 `server/app.py` 顶部。新增入口脚本时照抄这两行，否则 `import tools` 会失败。

## 4. 请求生命周期

以 `GET /api/stocks/600519/quality` 为例：

1. `api/stocks.py::_respond` 先算缓存键：`cache.params_key("quality", 8)` → `{"years": 8}`。
2. `cache.get` 查 `snapshot` 表：
   - 有 payload 且未过期 → 直接 200，`meta.stale=false`；
   - 有 payload 但超过 `TTL_DAYS` → 仍回旧数据，同时 `refresh.submit` 起后台任务，`meta.refresh` 带任务号；
   - 只有 error 记录 → 503，`detail.meta` 带失败信息；
   - 没有记录 → `refresh.submit` 后返回 `202 {status:"collecting", task_id}`。
3. 前端收到 202，`pollTask(task_id)` 每 2 秒查 `GET /api/tasks/{id}`，`done` 后重新请求同一地址。
4. 单个模块的 202 只提交该模块一个采集任务；整只股票刷新（`POST /api/stocks/{code}/refresh`）时按 `settings.KINDS` 顺序执行 `financial → quality → fscore → industry → relative → intrinsic → quote`。单步异常记进 `steps[].error` 后继续下一步，全部跑完才置 `done`/`failed`。

`refresh.submit` 以 code 去重：同一只股票已有任务在跑时，直接返回已有任务号，不会重复采集。

## 5. 数据模型

三张表，全部定义在 `server/models.py`。

**security** — 股票主表

| 字段 | 含义 |
|---|---|
| `code` | 主键，归一化后的代码（`600519`、`00700`） |
| `market` | `a` / `hk` / `us` |
| `name`、`sw1`、`sw2`、`sw3` | 名称与申万行业（来自行业映射缓存） |
| `last_viewed_at` | 最近查看时间，首页「最近查看」只读这个字段 |

**snapshot** — 模块结果快照

| 字段 | 含义 |
|---|---|
| `code` + `kind` + `params` | 唯一键 `uq_snapshot`；`params` 是 JSON 文本，如 `{"years": 8}`，无参数的模块为 `{}` |
| `payload` | 序列化后的 JSON（已过 `sanitize`） |
| `fetched_at` | 采集时间，TTL 判定依据 |
| `source`、`source_detail` | 数据来源描述，用于页面标注口径 |
| `error` | 采集失败的原始信息 |

同一模块不同年限是两条独立快照，互不覆盖。

**refresh_task** — 后台任务

| 字段 | 含义 |
|---|---|
| `kinds` | 本次要跑的模块列表（JSON） |
| `status` | `pending` / `running` / `done` / `failed` |
| `steps` | 每步结果 `[{kind,status,error?}]` |
| `created_at`、`started_at`、`finished_at`、`error` | 时间线与首个错误 |

数据库文件 `data/app.sqlite3`，开启 WAL 与 `busy_timeout=5000`，允许「后台线程写 + 请求线程读」并发。

## 6. 状态码与过期语义

| 码 | 触发条件 |
|---|---|
| 200 | 有可用快照（可能已过期，看 `meta.stale`） |
| 202 | 无快照，已提交采集任务，body 带 `task_id` |
| 400 | 代码非法；`intrinsic/calc` 的永续增速不小于 WACC；刷新请求没有有效模块 |
| 404 | 未知模块名、任务不存在、年报文件不存在 |
| 422 | 非 A 股请求 `financial` 以外的模块 |
| 503 | 快照只记录过失败，没有可用数据 |

`meta` 字段固定：`fetched_at`、`stale`、`stale_after_days`、`source`、`source_detail`、`refresh`、`quote_stale`。

- `stale_after_days` 取 `settings.TTL_DAYS`（30 天）。
- `quote` 不走快照缓存：`overview` 每次实时拉腾讯行情，失败则 `quote` 为 `null` 且 `quote_stale=true`。
- `reports` 也不进刷新链路：直接扫 `data/reports/{code}/*.pdf`，返回即时结果。

## 7. 采集器契约

每个采集器对外只有一个函数：

```python
def collect(code: str, years=None) -> dict:
    return {"payload": {...}, "source": "...", "source_detail": {...}}
```

约束：

- `payload` 必须是纯 Python 结构；numpy/pandas 标量、`NaN`/`inf`、`datetime` 由 `collectors.sanitize` 统一转换（`NaN`/`inf` → `null`，时间 → ISO 字符串）。
- `payload` 与 `meta` 平铺在同一层返回；`api` 负责往里塞 `meta`。
- `source` / `source_detail` 必须写清数据出处，页面上的来源标注来自这里。
- 在 `collectors/__init__.py` 的 `REGISTRY` 注册：`{kind: {"fn": collect, "years": 默认年限}}`。
- `fscore` 是唯一有「不适用」形态的采集器：`payload.applicable=false` 时只带 `reason`，不抛异常，前端据此显示「金融类不适用」。综合分的权重、锚点、等级线全在 `tools/f_screener/scoring.json`，改配置不需要改采集器。

### 新增一个模块

以「分红历史」为例，按顺序改：

1. `server/settings.py`：加默认年限常量，并把 kind 加进 `KINDS`。
2. 新建 `server/collectors/dividend.py`，实现 `collect(code, years)`。
3. `server/collectors/__init__.py`：import 并注册到 `REGISTRY`。
4. `server/api/stocks.py`：`_KINDS` 加 kind（决定是否可直接访问），`_YEARS` 加默认年限。
5. `web/src/views/StockDetail.vue`：`KINDS`/`TITLES` 加一项。
6. 新建展示组件，挂到详情页。
7. `tests/`：补一个离线用例（采集器打桩），必要时更新 fixture。

### 新增一个指标

只改两处：对应采集器的 payload 组装处、前端图表配置。不新增表、不改 API 路径、不改状态码。

### 新增一个市场

涉及面较广，按这个顺序确认：

1. `tools/financial_crawler/utils.py::normalize_code` 能否识别新代码格式。
2. 对应采集器里对 `market` 的分支（目前非 A 股只支持 `financial`）。
3. `server/api/stocks.py::get_module` 的 422 白名单。
4. `web` 端 `supported_kinds` 的展示分支。

「哪些市场支持哪些模块」目前分散在 `api/stocks.py`（`_KINDS` 与 422 分支）和 `overview` 的 `supported_kinds` 两处，新增市场时两处都要改。

## 8. 前端结构

- `router.js`：`/` 首页（搜索 + 最近查看）、`/stock/:code` 详情页。
- `api.js`：所有请求的唯一出口；`pollTask(id, onStep, timeoutMs=600000)` 每 2 秒轮询，`done`/`failed` 或超时（默认 10 分钟）才返回。
- `StockDetail.vue`：进入页面先拉 `overview`，再按 `supported_kinds` 并行拉六个模块；任一模块 202 就交给 `pollTask`，完成后重取该模块，不阻塞其他模块。
- 组件只做展示，不发请求（`ReportList.vue` 除外，它自己拉年报清单）；数值格式化、单位、缺失值展示都在组件内。

口径原则：不同工具的同名指标不做统一换算（例如归母净利润与净利润、毛利率的两套算法），页面按来源分别标注，让差异可见。

## 9. 与 CLI 的关系

同一批函数、两套外壳：

| | CLI | 平台 |
|---|---|---|
| 入口 | `python tools/xxx/cli.py` | `GET /api/stocks/{code}/{kind}` |
| 输出 | 文件写 `data/` | JSON 写 SQLite |
| 生命周期 | 跑完即结束 | 快照 + TTL + 后台刷新 |

一致性由 `tests/test_cli_parity.py` 守着：拿 `valuation quality` 生成的 CSV 与接口返回逐列比对（容差 1e-6）。改采集层时这个用例必须同步更新，否则说明口径变了。

## 10. 配置项

全部集中在 `server/settings.py`：

| 常量 | 值 | 改了会影响 |
|---|---|---|
| `DB_PATH` | `data/app.sqlite3` | 换库位置；测试用临时路径覆盖 |
| `REPORTS_DIR` | `data/reports` | 年报扫描与下载根目录 |
| `WEB_DIST` | `web/dist` | 前端产物位置；不存在时返回提示页 |
| `TTL_DAYS` | 30 | 所有快照的过期判定 |
| `FINANCIAL_YEARS` … `RELATIVE_YEARS` | 10/8/8/3/10/3 | 各模块默认年限，决定缓存键 |
| `WACC` / `GROWTH` / `TERMINAL_G` | 0.10 / 0.03 / 0.02 | DCF 默认假设，与 `tools/valuation/config.py` 保持一致 |
| `INDUSTRY_LEVEL` | 2 | 同行对比用申万几级（1/2/3） |
| `RELATIVE_PEER_LIMIT` | 30 | 估值分位取市值前 N 家 |
| `MAX_WORKERS` | 2 | 后台采集并发数 |
| `KINDS` | 7 个 kind | 刷新顺序与范围 |

## 11. 测试策略

- `pytest` 默认只跑离线用例（`pytest.ini` 里 `-m "not live"`），网络相关用例标了 `@pytest.mark.live`。
- `conftest.py` 提供三样东西：`client`（临时数据库的 TestClient）、`fixture_financial`（真实响应的裁剪快照）、`offline_collectors`（把 `financial` 采集器换成 fixture）。
- 测试不打真实网络、不依赖 `data/` 里的历史产物。
- 综合评分另有 `tests/test_composite.py`：`tests/fixtures/deep_metrics_600519.json` 是从四张财务 CSV 抽出的 47 列宽表，用来离线验证指标口径、锚点、等级边界与缺列降权。
- 改了采集器，要么更新 fixture，要么补断言；只改前端不动测试。

## 12. 已知约束

这些是当前设计接受的事实，不是待办：

- 后台采集是单进程 `ThreadPoolExecutor(max_workers=2)`，进程重启后未完成任务不会续跑。
- SQLite 单写者。并发写靠 WAL + 5 秒忙等待，极端并发下仍可能 `database is locked`。
- `refresh.submit` 的 `years` 对整批 kind 生效，没有「每个 kind 不同年限」的能力。
- 非 A 股仅支持财务趋势，其余模块固定 422。
- 行业映射的冷启动要遍历申万指数，首次可能数分钟；平台只读 `data/industry_map.json`，构建仍由 `tools/industry_profit` 负责，且带文件锁。
- 控制台输出依赖 `tools/common/console.py::ensure_console()`（`app.py` 启动时调用），否则 GBK 终端遇到特殊符号会崩。
- `tools/stock_reports/generate_docs.py` 没有命令行参数，不带参数运行会直接生成 DOCX。
- 综合评分的行业分位只覆盖 ROE、毛利率、净利率三个指标（同行缓存里只有这四个字段），其余指标是纯阈值；`--no-peers` 与 `validate.py` 默认走阈值模式。
- 金融股（银行/保险/证券）不参与综合评分，返回「金融类不适用」；Beneish M-Score 依赖应收账款、折旧等字段，字段缺失时该项直接降权而不是猜。

