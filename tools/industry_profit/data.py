"""数据获取：申万行业映射缓存构建、行业成分股财务指标。"""

import datetime
import json
import os
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import StringIO
from pathlib import Path
from typing import Optional

import akshare as ak
import pandas as pd
import requests
from bs4 import BeautifulSoup

from tools.industry_profit import config

_RE_CODE = re.compile(r"(\d{6})")
_LEGULEGU_URL = "https://legulegu.com/stockdata/index-composition"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def _strip_code(raw) -> str:
    m = _RE_CODE.search(str(raw))
    return m.group(1) if m else str(raw).strip()


def _to_pct(x):
    """'17.92%' / 'False' / 数字 → float 百分比（单位已去除）。"""
    if isinstance(x, (int, float)):
        return None if pd.isna(x) else float(x)
    if not isinstance(x, str):
        return None
    s = x.strip()
    if s in ("", "--", "False", "None"):
        return None
    if s.endswith("%"):
        s = s[:-1]
    try:
        return float(s)
    except ValueError:
        return None


def _legulegu_cons(sw_code: str) -> pd.DataFrame:
    """拉取申万行业成分股。legulegu 页面含 script/style，先剥离再解析。

    页面在限流时仍返回 200 但缺失表格（"No tables found"），调用方需重试。
    """
    url = f"{_LEGULEGU_URL}?industryCode={sw_code}"
    r = requests.get(url, headers=_HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    return pd.read_html(StringIO(str(soup)))[0]


def _retry_info(fn, retries: int = 5):
    """akshare 申万列表接口偶发解析失败（legulegu 降级页缺字段），退避重试。"""
    backoff = (2, 4, 8, 16, 30)
    for attempt in range(retries):
        try:
            return fn()
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(backoff[attempt])


# 全市场约 5000+ 只股票，缓存明显不足时提示重建
_MIN_CACHE_SIZE = 1000
# 数据源失败率超过此比例即判定构建失败，不写缓存（避免把残缺数据当好数据）
FAIL_TOLERANCE = 0.3
_HIERARCHY_CACHE = config.PROJECT_ROOT / "data" / "sw_hierarchy.json"

# 申万一级行业指数代码 → 行业名。legulegu 不可用时的降级源
# （index_component_sw 走申万指数官网，不依赖 legulegu；只能到一级粒度）。
_SW_INDEX_CODES = {
    "801010": "农林牧渔", "801030": "基础化工", "801040": "钢铁",
    "801050": "有色金属", "801080": "电子", "801110": "家用电器",
    "801120": "食品饮料", "801130": "纺织服饰", "801140": "轻工制造",
    "801150": "医药生物", "801160": "公用事业", "801170": "交通运输",
    "801180": "房地产", "801200": "商贸零售", "801210": "社会服务",
    "801230": "综合", "801710": "建筑材料", "801720": "建筑装饰",
    "801730": "电力设备", "801740": "国防军工", "801750": "计算机",
    "801760": "传媒", "801770": "通信", "801780": "银行",
    "801790": "非银金融", "801880": "汽车", "801890": "机械设备",
    "801950": "煤炭", "801960": "石油石化", "801970": "环保",
    "801980": "美容护理",
}


def _load_hierarchy():
    """申万二级/三级行业列表（含层级）。实时拉取失败时用本地缓存，冷启动失败则报错。"""
    try:
        second = _retry_info(ak.sw_index_second_info)
        third = _retry_info(ak.sw_index_third_info)
        payload = {
            "date": time.strftime("%Y-%m-%d"),
            "second": second.to_dict(orient="records"),
            "third": third.to_dict(orient="records"),
        }
        _HIERARCHY_CACHE.parent.mkdir(parents=True, exist_ok=True)
        _HIERARCHY_CACHE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return second, third
    except Exception:
        if _HIERARCHY_CACHE.exists():
            print("[警告] 申万层级实时获取失败，改用本地缓存")
            d = json.loads(_HIERARCHY_CACHE.read_text(encoding="utf-8"))
            return pd.DataFrame(d["second"]), pd.DataFrame(d["third"])
        raise RuntimeError("申万层级获取失败且无本地缓存（legulegu 不可用），请稍后重试")


def _lock_age() -> Optional[float]:
    """锁文件已存在多少秒；不存在返回 None。"""
    try:
        return time.time() - Path(config.LOCK_PATH).stat().st_mtime
    except OSError:
        return None


def _try_acquire_lock() -> bool:
    """原子建锁文件；返回 True 表示本进程持锁（finally 里必须释放）。"""
    path = Path(config.LOCK_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    except OSError as e:
        print(f"[警告] 行业映射锁不可用（{e}），本进程不加锁")
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"pid={os.getpid()}\nstart={datetime.datetime.now().isoformat()}\n")
    return True


def _release_lock() -> None:
    try:
        Path(config.LOCK_PATH).unlink()
    except OSError:
        pass


def _wait_for_cache() -> Optional[dict]:
    """别家正在建映射时轮询等它写缓存；返回 None 表示等不到、需要自己建。"""
    cache = Path(config.CACHE_PATH)
    start = time.time()
    while True:
        mapping = _read_cache(cache, refresh=False, quiet=True)
        if mapping is not None:
            print("  另一进程已完成行业映射构建，直接复用")
            return mapping

        age = _lock_age()
        if age is None:  # 锁没了但缓存仍不可用：持锁进程失败退出，自己来
            return None
        if age > config.LOCK_STALE_SECONDS:
            print(f"[警告] 行业映射构建锁已陈旧（{age:.0f}s），清除后由本进程构建")
            _release_lock()
            return None
        if time.time() - start > config.LOCK_WAIT_SECONDS:
            print(f"[警告] 等待行业映射超时（{config.LOCK_WAIT_SECONDS}s），改由本进程构建")
            return None
        time.sleep(1)


def _read_cache(cache: Path, refresh: bool, quiet: bool = False) -> Optional[dict]:
    """读缓存；强制刷新、缺失、损坏或不完整都返回 None（表示需要重建）。"""
    if refresh or not cache.exists():
        return None
    try:
        mapping = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if len(mapping) >= _MIN_CACHE_SIZE:
        return mapping
    if not quiet:
        print(f"[警告] 行业映射缓存不完整（{len(mapping)} 只），尝试重建")
    return None


def build_industry_map(refresh: bool = False, concurrency: int = 4) -> dict:
    """构建/加载 股票代码 → {简称, 申万1/2/3级, 市值} 全量映射。

    数据源按精度依次降级：
        1. legulegu —— 完整 1/2/3 级 + 真实市值
        2. 申万三级指数成分（akshare 走申万官网）—— 1/2/3 级完整，指数权重当市值
        3. 申万一级指数成分 —— 只有一级粒度，最粗

    构建阶段用 data/industry_map.lock 做进程间互斥：多个工具同时冷启时只有
    一个进程真去遍历几百个行业，其余等它写完后直接读缓存。
    """
    cache = Path(config.CACHE_PATH)
    mapping = _read_cache(cache, refresh)
    if mapping is not None:
        return mapping

    locked = _try_acquire_lock()
    if not locked:
        mapping = _wait_for_cache()
        if mapping is not None:
            return mapping
        locked = _try_acquire_lock()  # 等不到就尽量补票，补不到就无锁构建

    try:
        mapping = _read_cache(cache, refresh)  # 补票后再确认一次，别家可能刚写完
        if mapping is not None:
            return mapping

        try:
            return _build_map_legulegu(refresh, concurrency)
        except RuntimeError as e:
            print(f"[警告] legulegu 源不可用：{e}")

        try:
            return _build_map_sw_index()
        except RuntimeError as e:
            print(f"[警告] 申万三级指数源不可用：{e}")

        print("[提示] 降级到申万一级行业指数成分股（仅一级粒度，--level 2/3 会退化为一级）")
        return build_industry_map_index(refresh=True, concurrency=concurrency)
    finally:
        if locked:
            _release_lock()


def _build_map_legulegu(refresh: bool, concurrency: int) -> dict:
    """遍历申万三级行业拉 legulegu 成分股，构建 1/2/3 级全量映射。

    legulegu 间歇性故障/限流，构建时降并发、退避重试，并支持断点续建：
    已成功收录的行业在重跑 --refresh-cache 时跳过，避免整轮重抓。
    """
    cache = Path(config.CACHE_PATH)
    second, third = _load_hierarchy()
    # 二级行业名 → 一级行业名；三级行业代码 → (三级名, 二级名)
    second_parent = dict(zip(second["行业名称"], second["上级行业"]))
    third_levels = {
        row["行业代码"]: (row["行业名称"], row["上级行业"])
        for _, row in third.iterrows()
    }

    # 断点续建：载入旧缓存，只补抓尚未收录的行业
    mapping = {}
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        mapping.update(old)
        collected = {info.get("sw3_code") for info in old.values() if info.get("sw3_code")}
        todo = [c for c in third_levels if c not in collected]
        if todo != list(third_levels):
            print(f"  断点续建：跳过已收录的 {len(collected)} 个行业，补抓 {len(todo)} 个")
    else:
        todo = list(third_levels.keys())

    if not todo:
        print(f"  行业映射缓存已完整（{len(mapping)} 只），无需更新")
        return mapping

    # 快速探测：首个行业就抓不到，说明源整体不可用，直接放弃而不是 335 次退避重试
    try:
        _legulegu_cons(todo[0])
    except Exception as e:
        raise RuntimeError(f"legulegu 首个行业即失败（{type(e).__name__}），判定源不可用")

    total = len(todo)
    print(f"  遍历 {total} 个申万三级行业拉取成分股…")

    def fetch(code: str):
        backoff = (1, 2, 4, 8)
        df = None
        for attempt in range(4):
            try:
                df = _legulegu_cons(code)
                break
            except Exception:
                if attempt == 3:
                    return None
                time.sleep(backoff[attempt])
        sw3, sw2 = third_levels[code]
        sw1 = second_parent.get(sw2, "")
        rows = {}
        for _, row in df.iterrows():
            c = _strip_code(row["股票代码"])
            if not c or c in rows:
                continue
            cap = row.get("市值（亿元）")
            rows[c] = {
                "name": str(row["股票简称"]),
                "sw1": sw1,
                "sw2": sw2,
                "sw3": sw3,
                "sw3_code": code,
                "market_cap": None if pd.isna(cap) else float(cap),
            }
        return rows

    failed = 0
    done = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(fetch, c): c for c in todo}
        for fut in as_completed(futures):
            rows = fut.result()
            done += 1
            if rows:
                mapping.update(rows)
            else:
                failed += 1
            if done % 50 == 0 or done == total:
                print(f"    进度 {done}/{total}，已收录 {len(mapping)} 只，失败 {failed}")

    print(f"  行业映射构建完成，共 {len(mapping)} 只股票")
    if failed > total * FAIL_TOLERANCE:
        raise RuntimeError(
            f"legulegu 失败率过高（{failed}/{total} 个行业），判定构建失败，不写入缓存")
    if failed:
        print(f"  [警告] {failed}/{total} 个行业获取失败（多为 legulegu 故障/限流），"
              f"缓存不完整，重跑 --refresh-cache 会断点续建")

    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(cache)
    return mapping


def _build_map_sw_index(concurrency: int = 8) -> dict:
    """申万三级行业指数成分股映射（akshare 走申万官网，不依赖 legulegu）。

    遍历全部申万三级行业指数拉成分股，1/2/3 级名称完整，用指数权重代替绝对
    市值做行业加权。作为 legulegu 不可用时的中间档降级源，比一级指数源精确得多。
    """
    cache = Path(config.CACHE_PATH)
    second, third = _load_hierarchy()
    second_parent = dict(zip(second["行业名称"], second["上级行业"]))
    third_levels = {
        row["行业代码"]: (row["行业名称"], row["上级行业"])
        for _, row in third.iterrows()
    }
    total = len(third_levels)
    print(f"  遍历 {total} 个申万三级行业指数拉取成分股…")

    def fetch(sw3_code: str):
        sym = str(sw3_code).split(".")[0]
        try:
            df = _retry_info(lambda: ak.index_component_sw(symbol=sym), retries=3)
        except Exception:
            return None
        sw3, sw2 = third_levels[sw3_code]
        sw1 = second_parent.get(sw2, "")
        rows = {}
        for _, row in df.iterrows():
            c = _strip_code(row["证券代码"])
            if not c or c in rows:
                continue
            w = row.get("最新权重")
            rows[c] = {
                "name": str(row["证券名称"]),
                "sw1": sw1, "sw2": sw2, "sw3": sw3,
                "sw3_code": sw3_code,
                "market_cap": None if pd.isna(w) else float(w),
            }
        return rows

    failed = 0
    done = 0
    mapping = {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(fetch, c): c for c in third_levels}
        for fut in as_completed(futures):
            rows = fut.result()
            done += 1
            if rows:
                mapping.update(rows)
            else:
                failed += 1
            if done % 50 == 0 or done == total:
                print(f"    进度 {done}/{total}，已收录 {len(mapping)} 只，失败 {failed}")

    print(f"  申万三级指数映射构建完成，共 {len(mapping)} 只股票")
    if failed > total * FAIL_TOLERANCE:
        raise RuntimeError(f"申万三级指数失败率过高（{failed}/{total} 个行业）")
    if failed:
        print(f"  [警告] {failed}/{total} 个行业获取失败")

    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(cache)
    return mapping


def get_industry_members(mapping: dict, target: dict, level: int) -> list[str]:
    """返回目标公司所在行业（指定申万层级）的全部成分股代码。"""
    col = config.LEVEL_COL[level]
    val = target[col]
    return [c for c, info in mapping.items() if info.get(col) == val]


def mapping_granularity(mapping: dict) -> int:
    """行业映射可达的最细申万层级：3/2/1。

    降级源（申万一级指数）每只 sw1==sw2==sw3；legulegu 完整源必有 sw2!=sw1。
    纯数据派生即可判定，毫秒级，不改 build_industry_map 的返回结构。
    """
    for info in mapping.values():
        if info.get("sw3") and info["sw3"] != info.get("sw1"):
            return 3
        if info.get("sw2") and info["sw2"] != info.get("sw1"):
            return 2
    return 1


def fetch_stock_metrics(code: str, years: int) -> Optional[dict]:
    """取单只股票近 N 年年报各指标均值（无缓存直抓），失败返回 None。"""
    rows = fetch_raw_annual(code)
    return None if rows is None else _aggregate_annual(rows, years)


def fetch_raw_annual(code: str, max_years: int = config.RAW_ANNUAL_MAX_YEARS) -> Optional[list]:
    """抓单股原始年报序列（新→旧，至多 max_years 期），失败/无年报返回 None。

    缓存存原始序列而非聚合均值，roe 与 debt_ratio 逐年配对保存，任意 --years
    都能复用同一份数据，且保住 ROA 的逐年配对口径。
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = ak.stock_financial_abstract_ths(symbol=code, indicator="按报告期")
    except Exception:
        return None
    if df is None or df.empty or "报告期" not in df.columns:
        return None

    df["报告期"] = pd.to_datetime(df["报告期"], errors="coerce")
    annual = df[df["报告期"].dt.month == 12].dropna(subset=["报告期"])
    annual = annual.sort_values("报告期", ascending=False).head(max_years)
    if annual.empty:
        return None

    rows = []
    for _, row in annual.iterrows():
        def cell(name: str):
            return None if name not in row.index else _to_pct(row[name])
        rows.append({
            "date": row["报告期"].strftime("%Y-%m-%d"),
            "net_margin": cell("销售净利率"),
            "gross_margin": cell("销售毛利率"),
            "roe": cell("净资产收益率"),
            "debt_ratio": cell("资产负债率"),
        })
    return rows


def _aggregate_annual(rows: list, years: int) -> Optional[dict]:
    """原始年报序列 → 近 years 期均值 {net_margin, gross_margin, roe, roa}。"""
    if not rows:
        return None
    recent = rows[:years]

    def mean(key: str):
        vals = [r[key] for r in recent if r[key] is not None]
        return round(sum(vals) / len(vals), 2) if vals else None

    roa_vals = [r["roe"] * (1 - r["debt_ratio"] / 100)
                for r in recent if r["roe"] is not None and r["debt_ratio"] is not None]
    return {
        "net_margin": mean("net_margin"),
        "gross_margin": mean("gross_margin"),
        "roe": mean("roe"),
        "roa": round(sum(roa_vals) / len(roa_vals), 2) if roa_vals else None,
    }


def _metrics_cache_path(code: str) -> Path:
    return config.METRICS_CACHE_DIR / f"{code}.json"


def _load_metric_cache(code: str) -> Optional[dict]:
    path = _metrics_cache_path(code)
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return rec if isinstance(rec, dict) else None


def _save_metric_cache(code: str, rows: list) -> None:
    path = _metrics_cache_path(code)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "source": "ths_annual",
        "rows": rows,
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _cache_is_fresh(rec: dict, max_age_days: int) -> bool:
    fetched = rec.get("fetched_at")
    if not isinstance(fetched, str):
        return False
    try:
        born = datetime.datetime.fromisoformat(fetched)
    except ValueError:
        return False
    return (datetime.datetime.now() - born).days < max_age_days


def resolve_stock_metrics(code: str, years: int, force_fresh: bool = False,
                          max_age_days: int = config.METRICS_CACHE_MAX_AGE_DAYS) -> Optional[dict]:
    """按新鲜度取单股聚合指标。

    force_fresh（主角）：跳过缓存实时抓、抓完写缓存；抓失败返回 None，不回落旧缓存。
    同行：缓存新鲜直接复用；无/超龄实时抓并写缓存；抓失败但有超龄旧缓存则兜底，
    避免行业样本无故缩水。
    """
    rec = _load_metric_cache(code)
    rows = rec.get("rows") if rec else None

    if force_fresh:
        fresh = fetch_raw_annual(code)
        if fresh is None:
            return None
        _save_metric_cache(code, fresh)
        return _aggregate_annual(fresh, years)

    if rec is not None and _cache_is_fresh(rec, max_age_days):
        return _aggregate_annual(rows or [], years)

    fresh = fetch_raw_annual(code)
    if fresh is not None:
        _save_metric_cache(code, fresh)
        return _aggregate_annual(fresh, years)
    # 实时抓取失败：有（超龄）旧缓存就兜底，避免同行样本缩水
    return _aggregate_annual(rows or [], years) if rows else None


def fetch_metrics_batch(codes: list[str], years: int, concurrency: int = 8,
                        refresh: bool = False) -> dict[str, dict]:
    """并发取一批成分股聚合指标，返回 {代码: 指标}。refresh=True 全量实时重抓。"""
    result = {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(resolve_stock_metrics, c, years, refresh): c for c in codes}
        for fut in as_completed(futures):
            c = futures[fut]
            try:
                m = fut.result()
            except Exception:
                m = None
            if m:
                result[c] = m
    return result


def build_industry_map_index(refresh: bool = False, concurrency: int = 8) -> dict:
    """申万一级行业指数成分股映射（legulegu 不可用时的降级源）。

    遍历 31 个申万一级行业指数拉成分股，行业粒度只有一级（sw1=sw2=sw3），
    用指数权重当市值做加权（指数权重即市值权重）。结果缓存到独立 JSON，
    避免与 legulegu 的 1/2/3 级映射互相污染。
    """
    cache = Path(config.INDEX_CACHE)
    if cache.exists() and not refresh:
        mapping = json.loads(cache.read_text(encoding="utf-8"))
        if len(mapping) < _MIN_CACHE_SIZE:
            print(f"[警告] 指数成分映射缓存不完整（{len(mapping)} 只），建议 --refresh-cache 重建")
        return mapping

    print(f"  遍历 {len(_SW_INDEX_CODES)} 个申万一级行业指数拉取成分股…")

    def fetch(cn):
        code, name = cn
        try:
            df = _retry_info(lambda: ak.index_component_sw(symbol=code))
        except Exception:
            return None
        rows = {}
        for _, row in df.iterrows():
            c = _strip_code(row["证券代码"])
            if not c or c in rows:
                continue
            rows[c] = {
                "name": str(row["证券名称"]),
                "sw1": name, "sw2": name, "sw3": name,
                "market_cap": float(row["最新权重"]),
            }
        return rows

    failed = 0
    mapping = {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(fetch, cn): cn for cn in _SW_INDEX_CODES.items()}
        for fut in as_completed(futures):
            rows = fut.result()
            if rows:
                mapping.update(rows)
            else:
                failed += 1

    print(f"  指数映射构建完成，共 {len(mapping)} 只股票"
          + (f"，{failed} 个行业失败" if failed else ""))
    if failed:
        print(f"  [警告] {failed} 个行业指数获取失败，重跑 --refresh-cache 会重试")

    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(cache)
    return mapping
