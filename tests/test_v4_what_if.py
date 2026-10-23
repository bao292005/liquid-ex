from __future__ import annotations

import json

from liqex.engine import v3_rules as v3
from liqex.forensics.v4_what_if import actual_v3_outcome, load_spoke_configs, what_if_v4
from liqex.ingest.v3_liquidations import LiquidationEvent
from tests.fixtures import USDC, WETH, simple_position


def _write(tmp_path):
    reserve = lambda sym, cf: {
        "symbol": sym,
        "collateral_factor": cf,
        "max_liquidation_bonus": 10_500,
        "liquidation_fee": 1_000,
    }
    payload = {
        "spokes": [
            {
                "spoke": "A",
                "target_health_factor": 1_050_000_000_000_000_000,
                "health_factor_for_max_bonus": 900_000_000_000_000_000,
                "liquidation_bonus_factor": 9_000,
                "reserves": [reserve("WETH", 8_250), reserve("USDC", 0)],
            },
            {
                "spoke": "B",
                "target_health_factor": 1_200_000_000_000_000_000,
                "health_factor_for_max_bonus": 900_000_000_000_000_000,
                "liquidation_bonus_factor": 9_000,
                "reserves": [reserve("WETH", 8_250)],
            },
            {
                "spoke": "C",
                "target_health_factor": 1_100_000_000_000_000_000,
                "health_factor_for_max_bonus": 900_000_000_000_000_000,
                "liquidation_bonus_factor": 9_000,
                "reserves": [reserve("WBTC", 7_000)],
            },
        ]
    }
    path = tmp_path / "v4.json"
    path.write_text(json.dumps(payload))
    return path


def test_only_spokes_listing_the_collateral_are_used(tmp_path):
    configs = load_spoke_configs("WETH", _write(tmp_path))
    assert [c.label for c in configs] == ["A/WETH", "B/WETH"]
    assert load_spoke_configs("USDC", _write(tmp_path)) == []  # CF 0 is not collateral


def test_what_if_returns_one_result_per_spoke(tmp_path):
    position = simple_position()
    v3_out = v3.simulate_liquidation(position, WETH, USDC, v3.MAX_UINT256)
    event = LiquidationEvent(
        tx_hash="0x0",
        block=1,
        log_index=0,
        pool="0x0",
        collateral_asset=WETH,
        debt_asset=USDC,
        user=position.user,
        debt_to_cover=v3_out.debt_to_liquidate,
        liquidated_collateral_amount=v3_out.collateral_to_liquidator,
        liquidator="0x0",
        receive_a_token=False,
    )
    actual = actual_v3_outcome(event, v3_out.protocol_fee, v3_out.liquidation_bonus)
    rows = what_if_v4(position, event, actual, load_spoke_configs("WETH", _write(tmp_path)))
    assert len(rows) == 2
    assert all(r.result is not None for r in rows)
    # Same V3 baseline for every spoke; only the V4 side varies.
    assert len({r.result.v3_collateral_seized_base for r in rows}) == 1
