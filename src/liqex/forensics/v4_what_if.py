"""'What if this had been on Aave V4?' for one real V3 liquidation.

Runs the V4 liquidation rules over the pre-tx position once per live spoke that lists
the collateral, using parameters dumped from chain (``data/v4_params.json``). The
result is a range across spokes, never one number: the V3-to-V4 mapping is a judgement
call and the sign of the answer depends on the spoke.

The V4 engine underneath is validated against real V4 events (Gate 2, 235/235 exact); the
V3-position-to-V4-inputs mapping is not (no premium debt, identity hub share price).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from liqex.engine.counterfactual import CounterfactualResult, compare
from liqex.engine.types import LiquidationOutcome, PositionState
from liqex.engine.v4_rules import BonusUnderflow, InfeasibleConfig, V4LiquidationConfig
from liqex.ingest.v3_liquidations import LiquidationEvent

DEFAULT_PARAMS = Path("data/v4_params.json")


@dataclass(frozen=True)
class SpokeWhatIf:
    spoke: str
    result: CounterfactualResult | None
    skipped: str = ""


def load_spoke_configs(symbol: str, path: Path = DEFAULT_PARAMS) -> list[V4LiquidationConfig]:
    """One config per live spoke where ``symbol`` is usable as collateral."""
    payload = json.loads(path.read_text())
    configs = []
    for spoke in payload["spokes"]:
        for r in spoke["reserves"]:
            if r["symbol"] == symbol and r["collateral_factor"] > 0:
                configs.append(
                    V4LiquidationConfig(
                        target_health_factor=spoke["target_health_factor"],
                        health_factor_for_max_bonus=spoke["health_factor_for_max_bonus"],
                        liquidation_bonus_factor=spoke["liquidation_bonus_factor"],
                        max_liquidation_bonus=r["max_liquidation_bonus"],
                        collateral_factor=r["collateral_factor"],
                        liquidation_fee=r["liquidation_fee"],
                        label=f"{spoke['spoke']}/{symbol}",
                    )
                )
    return configs


def actual_v3_outcome(
    event: LiquidationEvent, protocol_fee: int, bonus_bps: int
) -> LiquidationOutcome:
    """The real V3 result, taken from the event rather than re-simulated."""
    return LiquidationOutcome(
        collateral_asset=event.collateral_asset,
        debt_asset=event.debt_asset,
        debt_to_liquidate=event.debt_to_cover,
        collateral_to_liquidator=event.liquidated_collateral_amount,
        protocol_fee=protocol_fee,
        liquidation_bonus=bonus_bps,
    )


def what_if_v4(
    pre: PositionState,
    event: LiquidationEvent,
    v3_outcome: LiquidationOutcome,
    configs: list[V4LiquidationConfig],
) -> list[SpokeWhatIf]:
    out = []
    for cfg in configs:
        try:
            result = compare(pre, event.collateral_asset, event.debt_asset, v3_outcome, cfg)
            out.append(SpokeWhatIf(cfg.label, result))
        except (InfeasibleConfig, BonusUnderflow) as exc:
            out.append(SpokeWhatIf(cfg.label, None, skipped=f"{type(exc).__name__}: {exc}"))
    return out
