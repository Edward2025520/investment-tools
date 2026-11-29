"""综合评分横截面体检：中证500 样本，看分布、相关性、缺失率与极端样本。

用法：
    python tools/f_screener/validate.py --limit 60

默认只用阈值打分（不抓同行），避免 N×同行 的网络开销；加 --with-peers 才带行业分位。
结果写入 data/screening/composite_validation_YYYYMMDD.md 与同名 .csv。
"""

import argparse
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

import pandas as pd

_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from tools.common.console import ensure_console
from tools.f_screener import data, f_score, financial, peers, scoring
from tools.screen_csi500 import data as csi_data

OUTPUT_DIR = _project_root / "data" / "screening"
CACHE_DIR = OUTPUT_DIR / "_composite_cache"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="综合评分横截面体检（中证500 样本）")
    parser.add_argument("--limit", type=int, default=60, help="取中证500 前 N 只（默认 60）")
    parser.add_argument("--years", type=int, default=8, help="财务数据年限（默认 8）")
    parser.add_argument("--with-peers", action="store_true", help="计算行业分位（慢）")
    parser.add_argument("--refresh", action="store_true", help="忽略本地缓存重新抓数")
    parser.add_argument("--output", type=Path, default=None, help="输出目录")
    return parser.parse_args()


def _cache_path(code: str) -> Path:
    return CACHE_DIR / f"{code}.json"


def _load_cache(code: str) -> dict | None:
    path = _cache_path(code)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_cache(code: str, rec: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_path(code).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


def collect_one(code: str, name: str, years: int, use_peers: bool) -> dict:
    metrics = data.build_metrics(code, years)
    if metrics.empty:
        return {"code": code, "name": name, "error": "无数据"}
    items, applied = f_score.score_9(metrics)
    peer = peers.load_peer_context(code) if use_peers else None
    comp = scoring.evaluate(metrics, peer=peer)
    values = comp.get("values") or {}
    dims = {d["key"]: d["score"] for d in comp.get("dims", [])}
    return {
        "code": code,
        "name": name,
        "composite": comp.get("total"),
        "grade": comp.get("grade"),
        "fscore": sum(1 for v in items if v is True),
        "applied": applied,
        "roe": values.get("roe"),
        "ocf_to_ni": values.get("ocf_to_ni"),
        "m_score": values.get("m_score"),
        "dims": dims,
        "fetched_at": dt.datetime.now().isoformat(timespec="seconds"),
    }


def spearman(a: list, b: list) -> float | None:
    """Spearman 秩相关；任一侧样本 <5 或方差为 0 时返回 None。"""
    pairs = [(x, y) for x, y in zip(a, b)
             if x is not None and y is not None
             and not (isinstance(x, float) and pd.isna(x))
             and not (isinstance(y, float) and pd.isna(y))]
    if len(pairs) < 5:
        return None
    s1 = pd.Series([p[0] for p in pairs]).rank()
    s2 = pd.Series([p[1] for p in pairs]).rank()
    if s1.std() == 0 or s2.std() == 0:
        return None
    return round(float(s1.corr(s2)), 3)


def _pct(sorted_vals: list, q: float) -> float | None:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round(q * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def build_report(recs: list[dict], skipped: list[dict], args) -> str:
    ok = [r for r in recs if r.get("composite") is not None]
    scores = sorted(r["composite"] for r in ok)
    lines = []
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines.append("# 综合评分横截面体检")
    lines.append("")
    lines.append(f"- 生成时间：{now}")
    lines.append(f"- 样本：中证500 前 {args.limit} 只；有效评分 {len(ok)} 只，金融股跳过 {len(skipped)} 只，"
                 f"失败 {len(recs) - len(ok)} 只")
    lines.append(f"- 模式：{'含行业分位' if args.with_peers else '仅阈值（不含行业分位）'}；财务年限 {args.years}")
    lines.append("")

    lines.append("## 1. 分数分布")
    lines.append("")
    if scores:
        mean = statistics.fmean(scores)
        std = statistics.pstdev(scores) if len(scores) > 1 else 0.0
        lines.append("| 指标 | 数值 |")
        lines.append("| --- | --- |")
        lines.append(f"| 均值 / 标准差 | {mean:.1f} / {std:.1f} |")
        lines.append(f"| 最小 / 最大 | {scores[0]:.1f} / {scores[-1]:.1f} |")
        for q, label in [(0.10, "P10"), (0.25, "P25"), (0.50, "P50"), (0.75, "P75"), (0.90, "P90")]:
            lines.append(f"| {label} | {_pct(scores, q):.1f} |")
    else:
        lines.append("无有效样本。")
    lines.append("")

    grades = {}
    for r in ok:
        grades[r.get("grade") or "-"] = grades.get(r.get("grade") or "-", 0) + 1
    lines.append("## 2. 等级分布")
    lines.append("")
    lines.append("| 等级 | 只数 | 占比 |")
    lines.append("| --- | --- | --- |")
    for g in ["A", "B", "C", "D", "数据不足"]:
        n = grades.get(g, 0)
        if n:
            lines.append(f"| {g} | {n} | {n / len(ok) * 100:.0f}% |")
    lines.append("")

    lines.append("## 3. 相关性（Spearman）")
    lines.append("")
    lines.append("| 对比 | 相关系数 |")
    lines.append("| --- | --- |")
    comp = [r["composite"] for r in ok]
    lines.append(f"| 综合分 vs 旧 F-Score | {spearman(comp, [r['fscore'] for r in ok])} |")
    lines.append(f"| 综合分 vs ROE（3年均值） | {spearman(comp, [r['roe'] for r in ok])} |")
    lines.append(f"| 综合分 vs 现金含量 OCF/净利 | {spearman(comp, [r['ocf_to_ni'] for r in ok])} |")
    lines.append(f"| 旧 F-Score vs ROE | {spearman([r['fscore'] for r in ok], [r['roe'] for r in ok])} |")
    lines.append("")
    lines.append("参考：综合分应主要随 ROE 与现金含量单调上升，与旧 F-Score 中等正相关"
                 "（0.3–0.7 属正常，过高说明没有提供新信息）。")
    lines.append("")

    lines.append("## 4. 各维度可用率")
    lines.append("")
    lines.append("| 维度 | 可用只数 | 可用率 |")
    lines.append("| --- | --- | --- |")
    keys = list(ok[0]["dims"].keys()) if ok and ok[0].get("dims") else []
    conf = scoring.load_config()
    dim_labels = {k: (conf["dimensions"].get(k) or {}).get("label", k) for k in keys}
    for key in keys:
        n = sum(1 for r in ok if r.get("dims", {}).get(key) is not None)
        lines.append(f"| {dim_labels.get(key, key)} | {n} | {n / len(ok) * 100:.0f}% |")
    lines.append("")

    flagged = [r for r in ok if r.get("m_score") is not None and r["m_score"] > -1.78]
    m_avail = [r for r in ok if r.get("m_score") is not None]
    lines.append("## 5. 盈余操纵预警")
    lines.append("")
    if m_avail:
        lines.append(f"- M-Score 可算 {len(m_avail)} 只，命中（> -1.78）{len(flagged)} 只，"
                     f"占比 {len(flagged) / len(m_avail) * 100:.0f}%")
    else:
        lines.append("- 全部样本 M-Score 字段缺失")
    lines.append("")

    lines.append("## 6. 极端样本")
    lines.append("")
    lines.append("| 排名 | 代码 | 简称 | 综合分 | 等级 | F-Score | ROE | 现金含量 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    ranked = sorted(ok, key=lambda r: r["composite"], reverse=True)
    for i, r in enumerate(ranked[:5], 1):
        lines.append(f"| 最好{i} | {r['code']} | {r['name']} | {r['composite']:.1f} | {r['grade']} | "
                     f"{r['fscore']} | {_fmt(r['roe'])} | {_fmt(r['ocf_to_ni'])} |")
    for i, r in enumerate(list(reversed(ranked[-5:])), 1):
        lines.append(f"| 最差{i} | {r['code']} | {r['name']} | {r['composite']:.1f} | {r['grade']} | "
                     f"{r['fscore']} | {_fmt(r['roe'])} | {_fmt(r['ocf_to_ni'])} |")
    lines.append("")
    lines.append("## 7. 结论提示")
    lines.append("")
    lines.append("- 若分布过度集中（90% 落在 50–70），说明锚点区间需要放宽。")
    lines.append("- 若 A 级占比过高（> 20%），说明门槛偏松或锚点给分过高。")
    lines.append("- 若某维度可用率 < 80%，说明对应字段在 THS 表里命名不稳定，需要补 FIELD_CANDIDATES。")
    lines.append("- 与 ROE 的相关性若 < 0.2，说明盈利维度权重不足或口径有偏差。")
    lines.append("")
    return "\n".join(lines)


def _fmt(v) -> str:
    return "-" if v is None else f"{v:g}"


def main() -> None:
    ensure_console()
    args = parse_args()

    items = csi_data.load_constituents()
    items = items[: args.limit]
    print(f"样本 {len(items)} 只，年限 {args.years}")

    recs, skipped = [], []
    for i, it in enumerate(items, 1):
        code = it.get("code") or it.get("证券代码")
        name = it.get("name") or it.get("证券简称") or ""
        if not code:
            continue
        is_fin, reason = financial.detect_financial(code, name=name)
        if is_fin:
            skipped.append({"code": code, "name": name, "reason": reason})
            print(f"[{i}/{len(items)}] {code} {name} 跳过（{reason}）")
            continue

        rec = None if args.refresh else _load_cache(code)
        if rec is None:
            try:
                rec = collect_one(code, name, args.years, args.with_peers)
            except Exception as e:
                rec = {"code": code, "name": name, "error": str(e)}
            if not rec.get("error"):
                _save_cache(code, rec)
        tag = rec.get("grade") or rec.get("error") or "-"
        score = rec.get("composite")
        print(f"[{i}/{len(items)}] {code} {name} 综合分 "
              f"{'-' if score is None else f'{score:.1f}'}（{tag}）")
        recs.append(rec)

    ok = [r for r in recs if r.get("composite") is not None]
    failed = [r for r in recs if r.get("error")]

    out_dir = args.output or OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d")
    md_path = out_dir / f"composite_validation_{stamp}.md"
    csv_path = out_dir / f"composite_validation_{stamp}.csv"

    report = build_report(recs, skipped, args)
    md_path.write_text(report, encoding="utf-8")
    print(f"\n体检报告已保存: {md_path}")

    rows = []
    for r in ok:
        row = {"代码": r["code"], "简称": r["name"], "综合分": r["composite"], "等级": r["grade"],
               "F-Score": r["fscore"], "适用项": r["applied"], "ROE": r["roe"],
               "现金含量": r["ocf_to_ni"], "M-Score": r["m_score"]}
        for k, v in (r.get("dims") or {}).items():
            row[f"维度_{k}"] = v
        rows.append(row)
    if rows:
        pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8-sig")
        print(f"体检明细已保存: {csv_path}")

    if failed:
        print(f"失败 {len(failed)} 只: " + ", ".join(r["code"] for r in failed))
    print(f"有效 {len(ok)} 只，跳过金融股 {len(skipped)} 只")


if __name__ == "__main__":
    main()
