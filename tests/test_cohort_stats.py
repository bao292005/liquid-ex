"""Cohort aggregation on a tiny synthetic file (no network)."""

from __future__ import annotations

import json

import pytest

from liqex.forensics.cohort_stats import (
    hf_after_table,
    load,
    regime_counts,
    rescue_summary,
    spoke_table,
    v3_summary,
)

WAD = 10**18
USD = 10**8


def _row(tx: str, **over) -> dict:
    base = {
        "tx": tx,
        "user": "0x" + tx[-1] * 40,
        "block": 100,
        "coll": "WETH",
        "debt": "USDC",
        "hf_pre": int(0.98 * WAD),
        "hf_after_v3": int(1.10 * WAD),
        "hf_after_min": WAD,
        "engine_exact": True,
        "v3_debt_repaid_base": 1000 * USD,
        "v3_bonus_bps": 10500,
        "min_reachable": True,
        "over_ratio": 4.0,
        "excess_collateral_base": 3000 * USD,
        "excess_bonus_base": 150 * USD,
        "repeat_in_block": False,
        "v4": [
            {
                "spoke": "BlueChip/WETH",
                "loss_v3_base": 50 * USD,
                "loss_v4_base": 40 * USD,
                "delta_base": 10 * USD,
                "debt_repaid_v4_base": 2000 * USD,
                "hf_after_v4": int(1.174 * WAD),
            },
            {
                "spoke": "Main/WETH",
                "loss_v3_base": 50 * USD,
                "loss_v4_base": 55 * USD,
                "delta_base": -5 * USD,
                "debt_repaid_v4_base": 2000 * USD,
                "hf_after_v4": int(1.24 * WAD),
            },
        ],
    }
    base.update(over)
    return base


@pytest.fixture
def cohort(tmp_path):
    rows = [
        _row("0x01"),
        _row("0x02", hf_after_v3=None, over_ratio=1.0, excess_bonus_base=0),
        _row("0x03", repeat_in_block=True),  # dropped
        {
            "tx": "0x04",
            "user": "0x" + "4" * 40,
            "block": 100,
            "error": "boom",
            "repeat_in_block": False,
        },
        _row("0x05", engine_exact=False, v4=[{"spoke": "X", "skipped": "InfeasibleConfig"}]),
    ]
    path = tmp_path / "cohort_unit.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return load(path)


def test_load_counts_rows_errors_and_drops_repeats(cohort):
    assert cohort.name == "unit"
    assert (cohort.rows, cohort.errors, cohort.repeat_in_block) == (5, 1, 1)
    assert len(cohort.positions) == 3
    assert cohort.engine_mismatch == 1  # kept, only counted


def test_huge_health_factor_does_not_break_loading(tmp_path):
    path = tmp_path / "cohort_big.jsonl"
    path.write_text(json.dumps(_row("0x01", hf_after_v3=4 * 10**20)) + "\n")
    assert load(path).positions["hf_after_v3"].iloc[0] == pytest.approx(4e20)


def test_v3_summary_numbers(cohort):
    s = v3_summary(cohort)
    assert s["analysed"] == 3 and s["repaid_usd"] == pytest.approx(3000)
    assert (s["over_n"], s["over_of"]) == (2, 3)  # the ratio-1.0 row is not "over"
    assert s["excess_bonus_usd"] == pytest.approx(300)
    assert s["excess_bonus_rate"] == pytest.approx(0.10)
    assert s["closed_share"] == pytest.approx(1 / 3)


def test_spoke_table_compares_rates_not_absolute_loss(cohort):
    t = spoke_table(cohort)
    blue = t.loc["BlueChip/WETH"]
    assert blue["n"] == 2  # the skipped spoke is excluded
    assert blue["repaid_x"] == pytest.approx(2.0)
    assert blue["rate_v3_pct"] == pytest.approx(5.0)  # 50 / 1000
    assert blue["rate_v4_pct"] == pytest.approx(2.0)  # 40 / 2000
    assert t.loc["Main/WETH", "worse_share"] == 1.0


def test_regime_counts_flip_by_spoke(cohort):
    assert regime_counts(cohort) == {"parameter_dependent": 2}


def test_hf_after_table_marks_closed_positions(cohort):
    t = hf_after_table(cohort)
    assert t.loc["V3 actual", "closed_pct"] == pytest.approx(33.3, abs=0.1)
    assert t.loc["V4 BlueChip/WETH", "median_hf"] == pytest.approx(1.174)
    assert t.loc["V3 minimum", "still_below_1_pct"] == 0.0


def test_rescue_summary_ignores_hopeless_and_reports_buckets(tmp_path):
    def rec(hf, top, debt=1000, coll=2000, bonus=50, tx="0x1"):
        return {
            "tx": tx, "user": "u", "hf_pre": hf, "top_up_base": top * USD, "debt_base": debt * USD,
            "collateral_base": coll * USD, "bonus_base": bonus * USD, "repeat_in_block": False,
        }  # fmt: skip

    rows = [rec(0.995, 10), rec(0.97, 100), rec(0.5, 5000, tx="0x3"), {"tx": "e", "user": "u",
            "error": "x", "repeat_in_block": False}]  # fmt: skip
    path = tmp_path / "rescue_unit.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    s = rescue_summary(path)
    assert (s["analysed"], s["kept"], s["hopeless"]) == (3, 2, 1)
    assert s["top_up_pct_median"] == pytest.approx(2.75)
    assert s["loss_exceeds_capital_share"] == pytest.approx(0.5)  # 10 < 50 yes, 100 < 50 no
    assert s["by_hf"]["0.99-1.0"]["n"] == 1 and s["by_hf"]["<0.95"]["n"] == 0
    assert s["liquidity_usd"] == pytest.approx(110)
