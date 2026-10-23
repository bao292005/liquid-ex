"""Differential tests of the V4 port against the deployed spokes.

``ISpoke.getLiquidationBonus`` exposes ``calculateLiquidationBonus`` as a view
function, which makes the bonus curve checkable against mainnet directly - no
Foundry fork, no real liquidation needed. This is the cheapest slice of Gate 2 and
it is the one that pins the curve the whole counterfactual turns on.

Marked ``network``; run with ``pytest -m network``. Results are served from the
SQLite call cache after the first run.
"""

from __future__ import annotations

import pytest

from liqex.chain.abi import decode_result, encode_call
from liqex.chain.rpc import ArchiveRpc, RevertError
from liqex.config.addresses import V4_SPOKES_BY_NAME
from liqex.engine import v4_rules as v4
from liqex.engine.math import WAD
from liqex.ingest import v4_params as vp

pytestmark = pytest.mark.network

GET_BONUS = "getLiquidationBonus(uint256,address,uint256)"

PROBE_USER = "0x0000000000000000000000000000000000000001"
"""Any address with no position: the getter falls back to the reserve's current
dynamic config, which is exactly the config the engine was handed."""

SPOKES = ("BlueChip", "Main", "LidoE", "Gold", "EthenaCorrelated", "Forex")

HEALTH_FACTORS = (
    WAD,  # exactly at the threshold: floor bonus, no underflow
    WAD - 10**15,
    98 * 10**16,
    95 * 10**16,
    92 * 10**16,
    90 * 10**16,  # at healthFactorForMaxBonus on several spokes
    85 * 10**16,
    50 * 10**16,
    0,
)


PINNED_BLOCK = 26_170_919
"""The block the engine's constants and ``data/v4_params.json`` were read at.

Pinned rather than derived from the chain head for two reasons: a validation gate
has to be reproducible, and a moving block number would miss the call cache on
every run, turning a free suite into a paid one.
"""


@pytest.fixture(scope="module")
def chain():
    return ArchiveRpc(), PINNED_BLOCK


@pytest.fixture(scope="module")
def collateral_reserves(chain):
    """Every live reserve usable as collateral, with its assembled engine config."""
    rpc, block = chain
    out = []
    for name in SPOKES:
        spoke = V4_SPOKES_BY_NAME[name]
        params = vp.read_spoke_params(rpc, spoke, block)
        for reserve in params.reserves:
            if reserve.collateral_factor:
                out.append((spoke, reserve, params.liquidation_config(reserve)))
    return out


def _on_chain_bonus(rpc, spoke, reserve_id: int, health_factor: int, block: int):
    try:
        raw = rpc.call(
            spoke.spoke, encode_call(GET_BONUS, (reserve_id, PROBE_USER, health_factor)), block
        )
    except RevertError:
        return "REVERT"
    return decode_result(["uint256"], raw)[0]


def _engine_bonus(config, health_factor: int):
    try:
        return v4.calculate_liquidation_bonus(config, health_factor)
    except v4.BonusUnderflow:
        return "REVERT"


def test_there_are_live_collateral_reserves(collateral_reserves):
    assert len(collateral_reserves) >= 10


def test_bonus_curve_matches_on_chain_exactly(chain, collateral_reserves):
    """Wei-exact agreement, not approximate. A single mismatch invalidates the port."""
    rpc, block = chain
    mismatches = []
    for spoke, reserve, config in collateral_reserves:
        for health_factor in HEALTH_FACTORS:
            expected = _on_chain_bonus(rpc, spoke, reserve.reserve_id, health_factor, block)
            actual = _engine_bonus(config, health_factor)
            if expected != actual:
                mismatches.append(
                    f"{spoke.name}/{reserve.symbol} HF={health_factor}: "
                    f"chain={expected} engine={actual}"
                )
    assert not mismatches, "\n".join(mismatches)


@pytest.mark.parametrize("health_factor", [WAD + 1, 12 * 10**17, 2 * WAD])
def test_both_revert_above_the_threshold(chain, collateral_reserves, health_factor):
    """The contract panics rather than clamping; the port must do the same.

    An unreachable revert inside bonus interpolation is the failure mode that
    deadlocked liquidations on the rsETH reserve, so this boundary is asserted
    rather than smoothed over.
    """
    rpc, block = chain
    spoke, reserve, config = collateral_reserves[0]
    assert _on_chain_bonus(rpc, spoke, reserve.reserve_id, health_factor, block) == "REVERT"
    assert _engine_bonus(config, health_factor) == "REVERT"


def test_live_configs_pinned_in_the_engine_still_match_chain(chain):
    """``v4_rules`` hardcodes three spoke configs; confirm they are still current.

    Governance can retune a spoke at any time. When this fails the pinned
    constants are stale, not wrong - re-dump and restate the affected findings.
    """
    rpc, block = chain
    expected = {
        "BlueChip": ("WETH", v4.BLUECHIP_WETH),
        "Main": ("WETH", v4.MAIN_WETH),
        "LidoE": ("wstETH", v4.LIDO_E_WSTETH),
    }
    for spoke_name, (symbol, pinned) in expected.items():
        params = vp.read_spoke_params(rpc, V4_SPOKES_BY_NAME[spoke_name], block)
        reserve = next(r for r in params.reserves if r.symbol == symbol and r.collateral_factor)
        live = params.liquidation_config(reserve)
        assert live.target_health_factor == pinned.target_health_factor, spoke_name
        assert live.health_factor_for_max_bonus == pinned.health_factor_for_max_bonus
        assert live.liquidation_bonus_factor == pinned.liquidation_bonus_factor
        assert live.max_liquidation_bonus == pinned.max_liquidation_bonus
        assert live.collateral_factor == pinned.collateral_factor
        assert live.liquidation_fee == pinned.liquidation_fee
