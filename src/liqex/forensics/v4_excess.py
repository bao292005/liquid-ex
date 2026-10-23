"""How much did a REAL Aave V4 liquidation take, compared with what was needed?

Phase 4. The pre-liquidation state is rebuilt exactly as the Gate 2 replay did (235/235 wei-exact),
so the inputs here are the ones the contract used. Three debt amounts are compared:

* ``minimum``: the least debt that lifts HF to exactly 1.0 (same yardstick as the V3 study);
* ``target``: what V4's rule asks for, enough to reach the spoke's ``targetHealthFactor``;
* ``actual``: what the liquidator repaid, from the event.

V4 deliberately repays up to a target above 1.0 (1.17 to 1.31 on live spokes), so "actual exceeds
minimum" is partly by design. ``ratio_vs_target`` separates that design choice from the liquidator
choosing to repay less than the target allows (the ``capped`` mode).

Health factor after the liquidation is recomputed from the event amounts::

    W' = W - collateral_value_removed * collateralFactor ,  D' = D - debt_value_restored

where ``W = HF * D`` is the collateral-factor-weighted collateral. Only the seized reserve's factor
changes, so this is exact when the position's other reserves are untouched.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from liqex.chain.rpc import ArchiveRpc
from liqex.engine.math import RAY, WAD, mul_div_down
from liqex.engine.v4_liquidation import to_value
from liqex.engine.v4_rules import (
    BonusUnderflow,
    calculate_liquidation_bonus,
    liquidation_penalty,
)
from liqex.forensics.v4_gate2 import MAX_UINT, _trace_prices
from liqex.ingest.v4_liquidations import V4LiquidationEvent, spoke_name
from liqex.ingest.v4_state import ReplayState, read_replay_state

USD = 10**26
"""Value units: 1 USD = 1e26."""
DEFAULT_PARAMS = Path("data/v4_params.json")


@dataclass(frozen=True)
class V4Excess:
    tx: str
    block: int
    spoke: str
    collateral: str
    debt: str
    mode: str
    hf_before: float
    hf_target: float
    hf_after: float | None
    """``None`` when the debt was fully repaid."""
    debt_usd: float
    collateral_removed_usd: float
    bonus_applied_bps: int
    """Liquidation bonus the contract used, offset by 10,000 (10,444 = 4.44%)."""
    realized_bonus_rate: float
    """``collateral_removed / debt_repaid - 1`` from the event amounts."""
    liquidator_share: float
    """Fraction of the seized collateral that went to the liquidator (rest = protocol fee)."""
    min_debt_usd: float | None
    """``None`` if even repaying all the debt cannot lift HF to 1.0."""
    target_debt_usd: float
    total_debt_usd: float
    full_close: bool

    @property
    def ratio_vs_min(self) -> float | None:
        return self.debt_usd / self.min_debt_usd if self.min_debt_usd else None

    @property
    def ratio_vs_target(self) -> float:
        return self.debt_usd / self.target_debt_usd if self.target_debt_usd else float("inf")

    @property
    def excess_bonus_usd(self) -> float | None:
        """Bonus paid on the debt beyond the minimum: what the borrower lost needlessly."""
        if self.min_debt_usd is None:
            return None
        return max(self.debt_usd - self.min_debt_usd, 0.0) * (self.bonus_applied_bps - 10_000) / 1e4

    @property
    def capped(self) -> bool:
        return self.mode.endswith("capped")


def symbol_table(path: Path = DEFAULT_PARAMS) -> dict[tuple[str, int], str]:
    payload = json.loads(path.read_text())
    return {
        (spoke["spoke"], r["reserve_id"]): r["symbol"]
        for spoke in payload["spokes"]
        for r in spoke["reserves"]
    }


def state_for_mode(rpc: ArchiveRpc, ev: V4LiquidationEvent, mode: str) -> ReplayState:
    """Rebuild the exact state a successful Gate 2 replay used (``"state/target"`` etc.)."""
    source, kind = mode.split("/")
    prices = _trace_prices(rpc, ev) if source == "trace" else None
    ask = MAX_UINT if kind == "target" else ev.debt_amount_restored
    ts = ev.timestamp or rpc.get_block_timestamp(ev.block)
    return read_replay_state(rpc, ev, ev.block - 1, ask, ts, prices)


def analyse(
    ev: V4LiquidationEvent, st: ReplayState, mode: str, symbols: dict[tuple[str, int], str]
) -> V4Excess:
    i, cfg = st.inputs, st.inputs.config
    hf = i.health_factor
    total_debt = i.total_debt_value_ray // RAY
    weighted = mul_div_down(hf, total_debt, WAD)

    debt_value = to_value(ev.debt_amount_restored, i.debt_decimals, i.debt_price)
    coll_value = to_value(ev.collateral_amount_removed, i.collateral_decimals, i.collateral_price)

    try:
        bonus = calculate_liquidation_bonus(cfg, hf)
    except BonusUnderflow:  # HF >= 1: not liquidatable at this state, report the floor bonus
        bonus = cfg.max_liquidation_bonus
    penalty = liquidation_penalty(cfg, bonus)

    def debt_for(target: int) -> int:
        return min(mul_div_down(total_debt, max(target - hf, 0), target - penalty), total_debt)

    min_debt = mul_div_down(total_debt, max(WAD - hf, 0), WAD - penalty)
    remaining = total_debt - debt_value
    hf_after = None
    if remaining > 0:
        after_weighted = weighted - mul_div_down(coll_value, cfg.collateral_factor, 10_000)
        hf_after = max(after_weighted, 0) / remaining

    name = spoke_name(ev.spoke)
    return V4Excess(
        tx=ev.tx_hash,
        block=ev.block,
        spoke=name,
        collateral=symbols.get((name, ev.collateral_reserve_id), str(ev.collateral_reserve_id)),
        debt=symbols.get((name, ev.debt_reserve_id), str(ev.debt_reserve_id)),
        mode=mode,
        hf_before=hf / WAD,
        hf_target=cfg.target_health_factor / WAD,
        hf_after=hf_after,
        debt_usd=debt_value / USD,
        collateral_removed_usd=coll_value / USD,
        bonus_applied_bps=bonus,
        realized_bonus_rate=(coll_value / debt_value - 1) if debt_value else 0.0,
        liquidator_share=(
            ev.collateral_shares_to_liquidator / ev.collateral_shares_liquidated
            if ev.collateral_shares_liquidated
            else 0.0
        ),
        min_debt_usd=(min_debt / USD) if min_debt <= total_debt else None,
        target_debt_usd=debt_for(cfg.target_health_factor) / USD,
        total_debt_usd=total_debt / USD,
        full_close=remaining <= 0,
    )
