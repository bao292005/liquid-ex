"""Self-consistency of the V4 excess analysis: feed it the engine's own output as the 'event'."""

from __future__ import annotations

import pytest

from liqex.engine.v4_liquidation import amount_restored, calculate_liquidation_amounts
from liqex.forensics.v4_excess import analyse
from liqex.ingest.v4_liquidations import V4LiquidationEvent
from liqex.ingest.v4_state import ReplayState
from tests.test_v4_gate2 import _ONE_TO_ONE, _SMALL, _inputs


def _event_from_engine(inputs, **overrides) -> tuple[V4LiquidationEvent, ReplayState]:
    a = calculate_liquidation_amounts(inputs, _ONE_TO_ONE)
    ev = V4LiquidationEvent(
        tx_hash="0x" + "ab" * 32,
        block=1,
        log_index=0,
        spoke="0x" + "00" * 20,
        collateral_reserve_id=0,
        debt_reserve_id=1,
        user="0x" + "11" * 20,
        liquidator="0x" + "22" * 20,
        receive_shares=False,
        debt_amount_restored=amount_restored(a, inputs.drawn_index),
        drawn_shares_liquidated=a.drawn_shares_to_liquidate,
        premium_shares_delta=0,
        premium_offset_ray_delta=0,
        premium_restored_ray=0,
        collateral_amount_removed=a.collateral_shares_to_liquidate,
        collateral_shares_liquidated=a.collateral_shares_to_liquidate,
        collateral_shares_to_liquidator=a.collateral_shares_to_liquidator,
    )
    ev = V4LiquidationEvent(**{**ev.__dict__, **overrides})
    return ev, ReplayState(
        inputs=inputs, hub=_ONE_TO_ONE, account_health_factor=inputs.health_factor
    )


SYMBOLS = {("0x" + "00" * 20, 0): "USDC", ("0x" + "00" * 20, 1): "USDC"}


def test_repaying_the_target_amount_lands_on_the_target_health_factor():
    ev, st = _event_from_engine(_inputs())
    r = analyse(ev, st, "state/target", SYMBOLS)
    assert r.ratio_vs_target == pytest.approx(1.0, abs=1e-6)
    assert r.hf_after == pytest.approx(r.hf_target, abs=2e-4)
    assert not r.full_close and not r.capped


def test_minimum_is_far_below_a_target_that_sits_well_above_one():
    ev, st = _event_from_engine(_inputs())
    r = analyse(ev, st, "state/target", SYMBOLS)
    # Closed form: debt(T) = D * (T - HF) / (T - penalty), penalty = bonus * collateralFactor.
    penalty = (r.bonus_applied_bps / 1e4) * 0.78
    expected = ((r.hf_target - r.hf_before) / (r.hf_target - penalty)) / (
        (1.0 - r.hf_before) / (1.0 - penalty)
    )
    assert r.ratio_vs_min == pytest.approx(expected, rel=1e-3)
    assert r.ratio_vs_min > 2 and r.excess_bonus_usd > 0


def test_dust_rule_forces_a_full_close_and_reports_no_health_factor():
    ev, st = _event_from_engine(_inputs(**_SMALL))
    r = analyse(ev, st, "state/target", SYMBOLS)
    assert r.full_close and r.hf_after is None
    assert r.ratio_vs_target > 1.0  # repaid more than the target asked for


def test_capped_mode_is_flagged_and_leaves_health_below_target():
    inputs = _inputs(debt_to_cover=100 * 10**6)
    ev, st = _event_from_engine(inputs)
    r = analyse(ev, st, "state/capped", SYMBOLS)
    assert r.capped and r.ratio_vs_target < 1.0
    assert r.hf_after < r.hf_target


def test_bonus_rate_matches_the_applied_bonus():
    ev, st = _event_from_engine(_inputs())
    r = analyse(ev, st, "state/target", SYMBOLS)
    # at HF 0.95 the bonus is within [min, max]; with a 1:1 price the seized/repaid ratio equals it
    assert r.realized_bonus_rate == pytest.approx((r.bonus_applied_bps - 10_000) / 1e4, abs=2e-3)
    assert 0 < r.liquidator_share <= 1.0
