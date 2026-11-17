"""Offline tests for liqex.sim.snapshot (file mẫu nhỏ, không RPC)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.types import PositionState
from liqex.sim import fast_v3
from liqex.sim.snapshot import (
    classify,
    load_snapshot,
    missing_price_fraction,
    position_from_dict,
    position_to_dict,
    read_snapshot,
    status_counts,
)

SAMPLE = Path(__file__).parent / "fixtures" / "sim_snapshot_sample.json"
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"


def test_load_default_only_ok():
    positions = load_snapshot(SAMPLE)
    assert len(positions) == 1
    p = positions[0]
    assert isinstance(p, PositionState)
    assert p.user.endswith("A1") and p.block == 23536461 and len(p.reserves) == 2


def test_load_statuses_and_counts():
    assert len(load_snapshot(SAMPLE, statuses=("ok", "no_position", "excluded_price"))) == 3
    assert len(load_snapshot(SAMPLE, statuses=("error",))) == 0  # không có position
    counts = status_counts(SAMPLE)
    assert counts == {"ok": 1, "no_position": 1, "no_debt": 0, "excluded_price": 1, "error": 1}


def test_roundtrip_exact():
    p = load_snapshot(SAMPLE)[0]
    assert position_from_dict(position_to_dict(p)) == p
    assert p.reserve(WETH).normalized_income == 1_050_000_000_000_000_000_000_000_000  # int chính xác
    assert p.emode.category_id == 0


def test_engine_runs_on_loaded_position():
    p = load_snapshot(SAMPLE)[0]
    # 10 WETH * 1.05 * 4528.696467 * 0.83 / (30000 * 1.06) ~ 1.2411
    hf = v3.calculate_account_data(p).health_factor / 1e18
    assert hf == pytest.approx(1.2411, abs=1e-3)
    batch, price = fast_v3.from_positions([p])
    assert fast_v3.health_factor(batch, price)[0] == pytest.approx(hf, rel=1e-6)


def test_classify_price_coverage():
    p = load_snapshot(SAMPLE)[0]
    both = {WETH.lower(), USDC.lower()}
    assert classify(p, both) == ("ok", 0.0, [])
    # thiếu USDC (nợ ~ 31.8k trong tổng ~ 79.3k giá trị) -> ~40% > 5%
    status, frac, gone = classify(p, {WETH.lower()})
    assert status == "excluded_price" and gone == ["USDC"] and 0.35 < frac < 0.45
    # thiếu đúng 1 tài sản nhỏ dưới ngưỡng vẫn ok
    small = dataclasses.replace(p.reserve(WETH), scaled_a_token_balance=10**21)
    p_big = dataclasses.replace(p, reserves=(small, p.reserve(USDC)))
    frac_small, _ = missing_price_fraction(p_big, {WETH.lower()})
    assert frac_small < 0.05 and classify(p_big, {WETH.lower()})[0] == "ok"


def test_classify_empty_and_no_debt():
    empty = position_from_dict(read_snapshot(SAMPLE)["users"][_key("a2")]["position"])
    assert classify(empty, set())[0] == "no_position"
    p = load_snapshot(SAMPLE)[0]
    no_debt = dataclasses.replace(p, reserves=(p.reserve(WETH),))
    assert classify(no_debt, {WETH.lower()})[0] == "no_debt"


def _key(suffix: str) -> str:
    return "0x" + "0" * 38 + suffix
