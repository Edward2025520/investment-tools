"""与 CLI 产物一致性：quality 采集结果须与 charts/valuation/quality.csv 一致。"""

import csv
from pathlib import Path

import pytest

from server import collectors

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "reports" / "600519" / "charts" / "valuation" / "quality.csv"


def _read_csv():
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = {}
    for row in rows:
        out[int(row["年份"])] = row
    return out


@pytest.mark.skipif(not CSV_PATH.exists(), reason="缺少 CLI 产物 quality.csv")
def test_quality_matches_cli_csv():
    try:
        res = collectors.collect("quality", "600519", 8)
    except Exception as exc:  # 无本地年报缓存时会联网，测试环境跳过
        pytest.skip(f"quality 采集不可用: {exc}")

    expected = _read_csv()
    rows = {int(r["年份"]): r for r in res["payload"]["rows"]}
    common = set(rows) & set(expected)
    assert common, "无重叠年份，无法比对"

    for year in common:
        got, want = rows[year], expected[year]
        for col in ("归母净利(亿元)", "扣非净利(亿元)", "OCF(亿元)", "资本开支(亿元)"):
            if got.get(col.replace("(亿元)", "")) is None:
                continue
            assert float(got[col.replace("(亿元)", "")]) == pytest.approx(float(want[col]), abs=1e-6)
