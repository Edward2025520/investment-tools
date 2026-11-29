import json
from pathlib import Path

import pandas as pd
import pytest

from tools.f_screener import cli as fs_cli
from tools.f_screener import data as fs_data
from tools.f_screener import financial as fs_fin
from tools.f_screener import peers, scoring

FIXTURE = Path(__file__).parent / "fixtures" / "deep_metrics_600519.json"


def load_frame() -> pd.DataFrame:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    df = pd.DataFrame({int(y): row for y, row in raw.items()}).T
    df.index = df.index.astype(int)
    return df.sort_index(ascending=False).astype(float)


@pytest.fixture()
def frame() -> pd.DataFrame:
    return load_frame()


def test_quality_ratio_matches_manual(frame):
    values = scoring.compute_metrics(frame)["values"]
    years = sorted(frame.index, reverse=True)[:3]
    ocf = sum(frame.at[y, "经营现金流"] for y in years)
    ni = sum(frame.at[y, "归母净利润"] for y in years)
    assert values["ocf_to_ni"] == pytest.approx(round(ocf / ni, 2))


def test_beneish_has_eight_indices(frame):
    res = scoring.beneish_m(frame)
    assert res is not None
    assert len(res["indices"]) == 8
    assert res["m"] < 0
    assert res["flag"] == (res["m"] > -1.78)


def test_anchor_score_boundaries_and_monotonic():
    cfg = scoring.load_config()
    anchors = cfg["dimensions"]["profitability"]["metrics"]["roe"]["anchors"]
    xs = [p[0] for p in anchors]
    assert scoring.anchor_score(min(xs) - 10, anchors) == anchors[0][1]
    assert scoring.anchor_score(max(xs) + 10, anchors) == anchors[-1][1]
    seq = [scoring.anchor_score(x, anchors) for x in range(-20, 80, 5)]
    assert seq == sorted(seq)
    assert scoring.anchor_score(None, anchors) is None


def test_grade_boundaries():
    assert scoring.grade_of(None, {}) == "数据不足"
    assert scoring.grade_of(80, {}) == "A"
    assert scoring.grade_of(79.99, {}) == "B"
    assert scoring.grade_of(65, {}) == "B"
    assert scoring.grade_of(64.99, {}) == "C"
    assert scoring.grade_of(50, {}) == "C"
    assert scoring.grade_of(49.99, {}) == "D"


def test_weights_sum_to_one():
    cfg = scoring.load_config()
    total = sum(float(d["weight"]) for d in cfg["dimensions"].values())
    assert total == pytest.approx(1.0, abs=1e-9)


def test_missing_column_downweights(frame):
    full = scoring.evaluate(frame)
    trimmed = scoring.evaluate(frame.drop(columns=["营业收入"]))
    assert trimmed["total"] is not None
    growth = next(d for d in trimmed["dims"] if d["key"] == "growth")
    assert growth["applied"] < growth["total"]
    assert growth["missing"]
    applied_w = sum(d["weight"] for d in trimmed["dims"] if d["score"] is not None)
    assert applied_w > 0.5
    assert trimmed["total"] != full["total"]


def test_parse_number_units():
    from tools.financial_crawler.akshare_client import _parse_number

    assert _parse_number("1.02万亿") == 10200.0
    assert _parse_number("853.10亿") == 853.1
    assert _parse_number("2873.49万") == 0.29
    assert _parse_number("17.92%") == 17.92
    assert _parse_number("") is None


def test_insufficient_dims_gives_none():
    result = scoring.score({"values": {}, "peer_values": {}, "years": [2024]})
    assert result["total"] is None
    assert result["grade"] == "数据不足"


def test_collector_skips_financial(monkeypatch):
    from server.collectors import fscore as collector

    monkeypatch.setattr(collector, "detect_financial", lambda *a, **k: (True, "银行"))
    out = collector.collect("000001", 8)
    assert out["payload"]["applicable"] is False
    assert "金融类不适用" in out["payload"]["reason"]


def test_collector_composite_offline(monkeypatch, frame):
    from server.collectors import fscore as collector

    monkeypatch.setattr(collector, "detect_financial", lambda *a, **k: (False, ""))
    monkeypatch.setattr(fs_data, "build_metrics", lambda code, years: frame)
    monkeypatch.setattr(fs_fin, "_fetch_name", lambda code: "贵州茅台")
    monkeypatch.setattr(peers, "load_peer_context", lambda *a, **k: {"available": False, "reason": ""})

    out = collector.collect("600519", 8)
    comp = out["payload"]["composite"]
    expected = scoring.evaluate(frame)
    assert comp["total"] == expected["total"]
    assert comp["grade"] == expected["grade"]
    assert len(comp["dims"]) == 5
    assert out["payload"]["applicable"] is True
    assert "综合分" in out["source_detail"]["composite"]
