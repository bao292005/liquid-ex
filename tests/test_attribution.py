"""Waterfall identities and the sample-case golden test (network)."""

from __future__ import annotations

import pytest

from liqex.engine import v3_rules as v3
from liqex.forensics.attribution import explain
from liqex.ingest.v3_liquidations import LiquidationEvent
from tests.fixtures import USDC, WETH, simple_position


def _event_from_engine(position, ask=v3.MAX_UINT256) -> LiquidationEvent:
    out = v3.simulate_liquidation(position, WETH, USDC, ask)
    return LiquidationEvent(
        tx_hash="0x0",
        block=1,
        log_index=0,
        pool="0x0",
        collateral_asset=WETH,
        debt_asset=USDC,
        user=position.user,
        debt_to_cover=out.debt_to_liquidate,
        liquidated_collateral_amount=out.collateral_to_liquidator,
        liquidator="0x0",
        receive_a_token=False,
    )


class TestWaterfall:
    def test_components_sum_to_gross_seizure(self):
        position = simple_position()
        e = explain(position, _event_from_engine(position))
        w = e.waterfall
        debt_base = w.debt_repaid * 10**2  # USDC 6dp at $1, 8dp base
        assert w.collateral_seized_base == debt_base + w.bonus_base
        assert w.bonus_base == w.protocol_fee_base + w.liquidator_bonus_base

    def test_engine_replays_its_own_event_exactly(self):
        position = simple_position()
        e = explain(position, _event_from_engine(position))
        assert e.waterfall.engine_matches_event

    def test_wrong_event_is_flagged(self):
        position = simple_position()
        event = _event_from_engine(position)
        bad = LiquidationEvent(
            **{
                **event.__dict__,
                "liquidated_collateral_amount": event.liquidated_collateral_amount + 2,
            }
        )
        assert not explain(position, bad).waterfall.engine_matches_event


class TestExcess:
    def test_close_factor_liquidation_is_excessive(self):
        position = simple_position()
        e = explain(position, _event_from_engine(position)).excess
        assert e.excess_debt > 0
        assert e.excess_collateral > 0
        assert e.excess_bonus_base > 0
        assert 2.2 < e.over_liquidation_ratio < 2.3
        # The actual call overshoots health; the minimum lands on the boundary.
        assert e.actual_hf_after > e.minimum_hf_after >= 10**18

    def test_minimum_call_has_no_excess(self):
        position = simple_position()
        minimum = explain(position, _event_from_engine(position)).excess.minimum
        event = _event_from_engine(position, ask=minimum.debt_to_cover)
        e = explain(position, event).excess
        assert e.excess_debt == 0
        assert e.over_liquidation_ratio == pytest.approx(1.0, abs=1e-6)


SAMPLE_TX = "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f"


@pytest.mark.network
def test_sample_liquidation_is_wei_exact_and_over_liquidated():
    from liqex.chain.rpc import ArchiveRpc
    from liqex.config.addresses import V3_CORE
    from liqex.forensics.reconstruct import explain_tx

    rec, e = explain_tx(ArchiveRpc(), V3_CORE, SAMPLE_TX)
    assert rec.event.block == 24365203
    assert e.waterfall.engine_matches_event
    assert e.health_factor_before < 10**18  # tx-time prices, not end-of-block N-1
    assert e.excess.excess_debt > 0


@pytest.mark.network
def test_sample_waterfall_matches_transfer_logs():
    from liqex.chain.rpc import ArchiveRpc
    from liqex.config.addresses import V3_CORE
    from liqex.forensics.attribution import build_waterfall
    from liqex.forensics.reconstruct import reconstruct
    from liqex.forensics.transfers import check_against_transfers
    from liqex.ingest.v3_position import read_reserve_registry

    rpc = ArchiveRpc()
    rec = reconstruct(rpc, V3_CORE, SAMPLE_TX)
    registry = read_reserve_registry(rpc, V3_CORE, rec.event.block - 1)
    a_token = next(r.a_token for r in registry.values() if r.asset == rec.event.collateral_asset)
    check = check_against_transfers(
        rpc.get_transaction_receipt(SAMPLE_TX),
        rec.event,
        build_waterfall(rec.pre, rec.event),
        a_token,
    )
    assert check.debt_paid and check.collateral_received and check.protocol_fee_moved


class TestCollateralCappedCall:
    """The liquidator asked for everything; the borrower's collateral was the binding cap."""

    def _insolvent(self):
        from tests.fixtures import position_of, usdc_debt, weth

        return position_of(weth(price_usd=2_000.0, amount=1.0), usdc_debt())

    def test_event_is_replayed_exactly(self):
        position = self._insolvent()
        e = explain(position, _event_from_engine(position))
        assert e.waterfall.engine_matches_event

    def test_taking_the_last_collateral_leaves_no_debt_behind(self):
        position = self._insolvent()
        e = explain(position, _event_from_engine(position))
        assert e.excess.actual_hf_after >= 2**128  # all debt burned as deficit: no HF left

    def test_replay_prefers_the_ask_that_reproduces_the_event(self):
        from liqex.forensics.attribution import replay_actual

        position = self._insolvent()
        event = _event_from_engine(position)
        outcome = replay_actual(position, event)
        assert outcome.collateral_to_liquidator == event.liquidated_collateral_amount
        assert outcome.debt_to_liquidate == event.debt_to_cover
