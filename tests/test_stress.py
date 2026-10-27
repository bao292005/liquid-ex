"""Stress engine (M8): hand-built price paths and positions, no network."""

from __future__ import annotations

from dataclasses import replace

import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.math import RAY
from liqex.engine.stress import compare_spokes, run_v3, run_v4, with_spoke_config
from liqex.engine.types import PositionState, ReserveState
from liqex.engine.v4_account import V4Holding, V4Position
from liqex.engine.v4_liquidation import HubPreview
from liqex.engine.v4_rules import LIDO_E_WSTETH, LIVE_SPOKE_CONFIGS, MAIN_WETH
from liqex.ingest.price_path import AssetPath, PricePath

ONE_TO_ONE = HubPreview(lambda x: x, lambda x: x, lambda x: x)
USD8 = 10**8
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
USDC = "0xA0b86991c6218b36c1d19D4a2E9Eb0cE3606eB48"
OTHER = "0x" + "77" * 20


def weth(amount: int = 10, cf: int = 8_000, rid: int = 0) -> V4Holding:
    shares = amount * 10**18
    return V4Holding(
        reserve_id=rid, symbol="WETH", decimals=18, price=2_000 * USD8,
        collateral_factor=cf, max_liquidation_bonus=10_500, liquidation_fee=1_000,
        is_collateral=True, is_borrowing=False, supplied_shares=shares, collateral_assets=shares,
        drawn_shares=0, premium_shares=0, premium_offset_ray=0, drawn_index=RAY, hub=ONE_TO_ONE,
    )  # fmt: skip


def usdc_debt(amount: int = 12_000, rid: int = 1) -> V4Holding:
    return V4Holding(
        reserve_id=rid, symbol="USDC", decimals=6, price=USD8,
        collateral_factor=0, max_liquidation_bonus=10_500, liquidation_fee=0,
        is_collateral=False, is_borrowing=True, supplied_shares=0, collateral_assets=0,
        drawn_shares=amount * 10**6, premium_shares=0, premium_offset_ray=0,
        drawn_index=RAY, hub=ONE_TO_ONE,
    )  # fmt: skip


def v4pos(*holdings: V4Holding) -> V4Position:
    return V4Position(
        spoke="Test", user="0x" + "11" * 20, block=100, holdings=holdings or (weth(), usdc_debt()),
        target_health_factor=1_100_000_000_000_000_000,
        health_factor_for_max_bonus=900_000_000_000_000_000,
        liquidation_bonus_factor=9_000,
    )  # fmt: skip


UNDERLYING = {0: WETH, 1: USDC}


def make_path(weth_mult: list[float], usdc_mult: list[float] | None = None) -> PricePath:
    """Raw oracle prices whose ratios are the given multipliers (base $1,000 / $1)."""
    usdc_mult = usdc_mult or [1.0] * len(weth_mult)
    return PricePath(
        scenario="test", start=1_000, end=1_000 + 25 * (len(weth_mult) - 1), step=25,
        oracle="0x" + "00" * 20,
        assets={
            WETH: AssetPath("WETH", 18, [str(round(1_000 * USD8 * m)) for m in weth_mult]),
            USDC: AssetPath("USDC", 6, [str(round(USD8 * m)) for m in usdc_mult]),
        },
        source_block_registry=1_000,
    )  # fmt: skip


# 10 WETH at $2,000, CF 80% -> $16,000 weighted against $12,000 USDC: HF 1.333.
CRASH = [1.0, 0.95, 0.70, 0.60, 0.55, 0.80]


def v3_reserve(asset, symbol, decimals, price_usd, supplied, borrowed, rid, lt=8_000):
    return ReserveState(
        asset=asset, symbol=symbol, decimals=decimals, reserve_id=rid, price=price_usd * USD8,
        ltv=7_500, liquidation_threshold=lt, liquidation_bonus=10_500,
        liquidation_protocol_fee=1_000, normalized_income=RAY, normalized_debt=RAY,
        scaled_a_token_balance=supplied, scaled_variable_debt=borrowed,
        used_as_collateral=supplied > 0, is_borrowed=borrowed > 0,
    )  # fmt: skip


def v3pos(extra: ReserveState | None = None) -> PositionState:
    """Same wallet as :func:`v4pos` under V3: 10 WETH (LT 80%) against 12,000 USDC."""
    reserves = (
        v3_reserve(WETH, "WETH", 18, 2_000, 10 * 10**18, 0, rid=0),
        v3_reserve(USDC, "USDC", 6, 1, 0, 12_000 * 10**6, rid=1),
    )
    return PositionState(
        user="0x" + "22" * 20, block=100, market="V3 Core",
        reserves=reserves + ((extra,) if extra else ()),
    )  # fmt: skip


class TestV3:
    def test_flat_prices_give_no_events(self):
        run = run_v3(v3pos(), make_path([1.0] * 4))
        assert run.events == [] and run.rules == "v3"

    def test_crash_liquidates_and_hf_rises(self):
        run = run_v3(v3pos(), make_path(CRASH))
        assert run.events and run.totals["first_liquidation_block"] == 1_050
        for e in run.events:
            assert e["hf_after"] is None or e["hf_after"] >= e["hf_before"]

    def test_first_event_matches_simulate_liquidation(self):
        run = run_v3(v3pos(), make_path(CRASH))
        shocked = replace(
            v3pos(),
            reserves=(
                replace(v3pos().reserve(WETH), price=1_400 * USD8),
                v3pos().reserve(USDC),
            ),
        )
        out = v3.simulate_liquidation(shocked, WETH, USDC, v3.MAX_UINT256)
        e = run.events[0]
        assert e["debt_repaid_usd"] == out.debt_to_liquidate / 10**6
        assert e["collateral_seized_usd"] == (out.collateral_seized * 1_400 * USD8 // 10**18) / USD8
        assert e["protocol_fee_usd"] == (out.protocol_fee * 1_400 * USD8 // 10**18) / USD8
        assert e["close_factor_capped"] == out.close_factor_capped

    def test_deterministic_and_totals(self):
        a, b = run_v3(v3pos(), make_path(CRASH)), run_v3(v3pos(), make_path(CRASH))
        assert a == b
        assert a.totals["bonus_lost_usd"] == pytest.approx(sum(e["bonus_usd"] for e in a.events))

    def test_bad_debt_stops(self):
        run = run_v3(v3pos(), make_path([1.0, 0.3, 0.2]))
        assert len(run.events) == 1 and run.events[0]["bad_debt"]
        assert "bad_debt" in run.flags
        assert run.final.debts == ()

    def test_balances_never_negative(self):
        run = run_v3(v3pos(), make_path(CRASH + [0.3]))
        for r in run.final.reserves:
            assert r.scaled_a_token_balance >= 0 and r.scaled_variable_debt >= 0

    def test_cap_per_point(self):
        run = run_v3(v3pos(), make_path(CRASH), max_liq_per_point=1)
        assert all(e["k"] == 1 for e in run.events)


class TestV4Basics:
    def test_flat_prices_give_no_events(self):
        run = run_v4(v4pos(), make_path([1.0] * 5), underlying=UNDERLYING)
        assert run.events == []
        assert run.totals["n_liquidations"] == 0
        assert [round(h, 4) for _, h in run.hf_series] == [1.3333] * 5

    def test_crash_liquidates_and_each_event_raises_hf(self):
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        assert run.events
        for e in run.events:
            assert e["hf_before"] < 1
            assert e["hf_after"] is None or e["hf_after"] >= e["hf_before"]
        assert run.totals["first_liquidation_block"] == 1_050  # m = 0.70 -> HF 0.933

    def test_deterministic(self):
        a = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        b = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        assert a == b

    def test_totals_are_sums_of_events(self):
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        t = run.totals
        assert t["bonus_lost_usd"] == pytest.approx(sum(e["bonus_usd"] for e in run.events))
        assert t["debt_repaid_usd"] == pytest.approx(sum(e["debt_repaid_usd"] for e in run.events))
        assert t["protocol_fee_usd"] == pytest.approx(
            sum(e["protocol_fee_usd"] for e in run.events)
        )
        for e in run.events:
            assert e["bonus_usd"] > 0
            assert 0 < e["protocol_fee_usd"] < e["bonus_usd"]

    def test_symbol_match_without_underlying(self):
        a = run_v4(v4pos(), make_path(CRASH))
        b = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        assert a.events == b.events
        assert "matched_by_symbol" in a.flags and "matched_by_symbol" not in b.flags

    def test_premium_is_flagged_unverified(self):
        pos = replace(v4pos(), risk_premium=500)
        assert "premium_unverified" in run_v4(pos, make_path(CRASH), underlying=UNDERLYING).flags
        assert "premium_unverified" not in run_v4(v4pos(), make_path(CRASH)).flags

    def test_input_position_is_not_mutated(self):
        pos = v4pos()
        run_v4(pos, make_path(CRASH), underlying=UNDERLYING)
        assert pos == v4pos()

    def test_balances_never_negative(self):
        run = run_v4(v4pos(), make_path(CRASH + [0.3, 0.2]), underlying=UNDERLYING)
        for h in run.final.holdings:
            assert h.supplied_shares >= 0 and h.collateral_assets >= 0
            assert h.drawn_shares >= 0 and h.debt_ray() >= 0

    def test_prices_are_not_carried_between_points(self):
        # After the crash, the last point is back at 0.80: HF is computed at 0.80, not at 0.55.
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        weth_after = run.final.holding(0)
        assert weth_after.price == 2_000 * USD8 * 80 // 100


class TestV4Limits:
    def test_at_most_max_liquidations_per_point(self):
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING, max_liq_per_point=1)
        blocks = [e["block"] for e in run.events]
        assert len(blocks) == len(set(blocks))
        assert all(e["k"] == 1 for e in run.events)

    def test_default_cap_is_20(self):
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        assert all(e["k"] <= 20 for e in run.events)

    def test_cap_reached_is_reported(self):
        # Cap 0: HF stays below 1 and the run says why nothing happened.
        run = run_v4(v4pos(), make_path(CRASH), underlying=UNDERLYING, max_liq_per_point=0)
        assert run.events == []
        assert {"block": 1_050, "reason": "max_liq_per_point"} in run.stop_reasons

    def test_bad_debt_stops_the_run(self):
        # m = 0.3: $6,000 of WETH against $12,000 of USDC; everything is seized, rest written off.
        run = run_v4(v4pos(), make_path([1.0, 0.3, 0.2, 0.1]), underlying=UNDERLYING)
        assert len(run.events) == 1
        assert run.events[0]["bad_debt"] and run.events[0]["unpaid_usd"] > 0
        assert "bad_debt" in run.flags
        assert not run.final.holding(1).is_borrowing
        assert [h for _, h in run.hf_series][2:] == [None, None]


class TestCompareSpokes:
    def test_one_assumed_run_per_live_spoke(self):
        runs = compare_spokes(v4pos(), make_path(CRASH), underlying=UNDERLYING)
        assert [r.spoke for r in runs] == [c.label for c in LIVE_SPOKE_CONFIGS]
        assert all(r.flags[0] == "assumed" for r in runs)
        assert all(r.events for r in runs)

    def test_parameters_really_change(self):
        pos = with_spoke_config(v4pos(), MAIN_WETH)
        assert pos.target_health_factor == MAIN_WETH.target_health_factor
        assert pos.holding(0).max_liquidation_bonus == MAIN_WETH.max_liquidation_bonus
        assert pos.holding(0).collateral_factor == 8_000  # own CF kept by default
        assert with_spoke_config(v4pos(), MAIN_WETH, "preset").holding(0).collateral_factor == 8_300
        # A higher target HF repays more at the first liquidation.
        runs = compare_spokes(
            v4pos(), make_path(CRASH), [LIDO_E_WSTETH, MAIN_WETH], underlying=UNDERLYING
        )
        assert runs[0].events[0]["debt_repaid_usd"] < runs[1].events[0]["debt_repaid_usd"]

    def test_infeasible_config_is_reported_not_dropped(self):
        # Legal with its own CF (1.3 * 0.70), illegal with the wallet's CF (1.3 * 0.80 >= 1).
        cfg = replace(
            MAIN_WETH, max_liquidation_bonus=13_000, collateral_factor=7_000, label="Huge bonus"
        )
        runs = compare_spokes(v4pos(), make_path(CRASH), [cfg, MAIN_WETH], underlying=UNDERLYING)
        assert runs[0].flags == ["assumed", "infeasible"] and runs[0].events == []
        assert runs[1].events

    def test_does_not_judge(self):
        for r in compare_spokes(v4pos(), make_path(CRASH), underlying=UNDERLYING):
            assert not any(k in r.totals for k in ("better", "worse", "verdict"))


class TestMissingAssets:
    def xyz(self) -> V4Holding:
        return replace(weth(5, rid=2), symbol="XYZ")  # $10,000 of collateral with no path

    def test_missing_value_pct_and_warning(self):
        pos = v4pos(weth(), usdc_debt(), self.xyz())
        run = run_v4(pos, make_path(CRASH), underlying={**UNDERLYING, 2: OTHER})
        # $10,000 of $20,000 + $10,000 + $12,000
        assert run.missing_value_pct == pytest.approx(100 * 10_000 / 42_000)
        assert run.assets_missing == [OTHER]
        assert "missing_value_over_20pct" in run.flags

    def test_missing_asset_keeps_its_price(self):
        pos = v4pos(weth(), usdc_debt(), self.xyz())
        run = run_v4(pos, make_path(CRASH), underlying={**UNDERLYING, 2: OTHER})
        assert run.final.holding(2).price == 2_000 * USD8

    def test_no_warning_below_20pct(self):
        pos = v4pos(weth(), usdc_debt(), replace(weth(1, rid=2), symbol="XYZ"))
        run = run_v4(pos, make_path(CRASH), underlying={**UNDERLYING, 2: OTHER})
        assert 0 < run.missing_value_pct < 20
        assert "missing_value_over_20pct" not in run.flags

    def test_v3_missing_asset(self):
        pos = v3pos(extra=v3_reserve(OTHER, "XYZ", 18, 2_000, 5 * 10**18, 0, rid=2))
        run = run_v3(pos, make_path(CRASH))
        assert run.assets_missing == [OTHER]
        assert run.missing_value_pct == pytest.approx(100 * 10_000 / 42_000, rel=1e-6)
        assert "missing_value_over_20pct" in run.flags

    def test_unmapped_reserve_counts_as_missing(self):
        pos = v4pos(weth(), usdc_debt(), self.xyz())
        run = run_v4(pos, make_path(CRASH))  # symbol XYZ is not in the path
        assert run.assets_missing == ["symbol:XYZ"]
