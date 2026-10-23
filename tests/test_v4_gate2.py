"""Gate 2 regression: the Python port must reproduce real V4 events exactly (network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from liqex.chain.rpc import ArchiveRpc
from liqex.engine.v4_liquidation import (
    HubPreview,
    MustNotLeaveDust,
    V4LiquidationInputs,
    calculate_liquidation_amounts,
)
from liqex.engine.v4_rules import V4LiquidationConfig
from liqex.forensics.v4_gate2 import replay_event
from liqex.ingest.v4_liquidations import load_v4_liquidations

LOGS = Path(__file__).resolve().parents[1] / "data" / "v4_liquidation_logs.jsonl"


@pytest.mark.network
@pytest.mark.parametrize("index", [0, 100, 234])
def test_replay_reproduces_real_event(index):
    events = load_v4_liquidations(LOGS)
    result = replay_event(ArchiveRpc(), events[index])
    assert result.exact, (result.mode, result.mismatched, result.error)


@pytest.mark.network
def test_results_file_is_all_exact():
    rows = json.loads((LOGS.parent / "gate2_results.json").read_text())
    assert rows and all(r["exact"] for r in rows)


def _inputs(**kw) -> V4LiquidationInputs:
    cfg = V4LiquidationConfig(
        target_health_factor=1_200_000_000_000_000_000,
        health_factor_for_max_bonus=900_000_000_000_000_000,
        liquidation_bonus_factor=9000,
        max_liquidation_bonus=10500,
        collateral_factor=7800,
        liquidation_fee=1000,
    )
    base = dict(  # noqa: C408
        health_factor=950_000_000_000_000_000,
        # 10,000 USD of debt: value units are 1e26/USD, scaled again by RAY
        total_debt_value_ray=10_000 * 10**26 * 10**27,
        supplied_shares=20_000 * 10**6,
        drawn_shares=10_000 * 10**6,
        premium_debt_ray=0,
        drawn_index=10**27,
        collateral_decimals=6,
        debt_decimals=6,
        collateral_price=10**8,
        debt_price=10**8,
        config=cfg,
        debt_to_cover=2**256 - 1,
    )
    base.update(kw)
    return V4LiquidationInputs(**base)


_SMALL = {  # $1,200 of debt: the ~$366 target repayment would leave ~$834 < $1,000 dust
    "drawn_shares": 1_200 * 10**6,
    "total_debt_value_ray": 1_200 * 10**26 * 10**27,
}
_ONE_TO_ONE = HubPreview(lambda x: x, lambda x: x, lambda x: x)


def test_target_hf_liquidates_only_part_of_the_debt():
    a = calculate_liquidation_amounts(_inputs(), _ONE_TO_ONE)
    assert 0 < a.drawn_shares_to_liquidate < 10_000 * 10**6
    assert a.collateral_shares_to_liquidator < a.collateral_shares_to_liquidate


def test_debt_cap_binds_when_liquidator_asks_for_less():
    a = calculate_liquidation_amounts(_inputs(debt_to_cover=100 * 10**6), _ONE_TO_ONE)
    assert a.drawn_shares_to_liquidate == 100 * 10**6


def test_debt_dust_forces_full_repayment():
    a = calculate_liquidation_amounts(_inputs(**_SMALL), _ONE_TO_ONE)
    assert a.drawn_shares_to_liquidate == 1_200 * 10**6


def test_ask_below_required_amount_reverts():
    with pytest.raises(MustNotLeaveDust):
        calculate_liquidation_amounts(_inputs(**_SMALL, debt_to_cover=400 * 10**6), _ONE_TO_ONE)
