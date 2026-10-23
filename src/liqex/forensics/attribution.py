"""Where the money went in one V3 liquidation, and how much of it was unnecessary.

Pure arithmetic over a reconstructed pre-transaction :class:`PositionState` and the
``LiquidationCall`` event; no network. All values in Aave base currency (USD, 8 dp)
unless the name says otherwise.

Waterfall for the collateral the borrower lost::

    gross collateral seized  = debt repaid  +  bonus
    bonus                    = protocol fee +  liquidator bonus

The "excess" compares the actual call with the smallest call that restores HF >= 1
(:func:`liqex.engine.min_necessary.minimum_liquidation`), both under the same bonus
and protocol-fee rules, so the difference is attributable to the close factor alone.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.engine import v3_rules as v3
from liqex.engine.min_necessary import MinimumLiquidation, minimum_liquidation
from liqex.engine.types import LiquidationOutcome, PositionState, ReserveState
from liqex.ingest.v3_liquidations import LiquidationEvent

MAX_ASK = 2**256 - 1


def _value(amount: int, reserve: ReserveState) -> int:
    return amount * reserve.price // reserve.asset_unit


@dataclass(frozen=True)
class Waterfall:
    debt_repaid: int
    collateral_seized: int
    """Gross collateral leaving the borrower (liquidator payout + protocol fee), asset units."""
    collateral_seized_base: int
    bonus_base: int
    protocol_fee_base: int
    liquidator_bonus_base: int

    protocol_fee: int
    """Protocol fee in collateral-asset units."""
    engine_matches_event: bool
    """Engine reproduced the event's collateral payout exactly (wei)."""


@dataclass(frozen=True)
class Excess:
    minimum: MinimumLiquidation
    excess_debt: int
    """Debt repaid beyond the minimum, debt-asset units."""
    excess_collateral: int
    """Extra collateral taken beyond the minimum, collateral-asset units."""
    excess_collateral_base: int
    excess_bonus_base: int
    """Extra bonus (to liquidator + treasury) paid because of the over-liquidation."""
    actual_hf_after: int
    minimum_hf_after: int
    over_liquidation_ratio: float
    """actual debt repaid / minimum debt repaid; 1.0 means no excess."""


@dataclass(frozen=True)
class Explanation:
    event: LiquidationEvent
    health_factor_before: int
    waterfall: Waterfall
    excess: Excess


def _matches(outcome: LiquidationOutcome, event: LiquidationEvent) -> bool:
    return (
        outcome.debt_to_liquidate == event.debt_to_cover
        and outcome.collateral_to_liquidator == event.liquidated_collateral_amount
    )


def replay_actual(pre: PositionState, event: LiquidationEvent) -> LiquidationOutcome:
    """The engine's outcome for the call that produced ``event``.

    The event holds the debt actually repaid, not what the liquidator asked for. Replaying with
    that amount is exact when the close factor was the binding cap. When the call was capped by
    the borrower's collateral instead, the liquidator asked for uint256.max, and only that ask
    reproduces the payout and the protocol fee to the wei (checked on 32 rows of the Oct 2025
    cohort). Try both; if neither matches, return the first so the mismatch stays visible.
    """
    first = v3.simulate_liquidation(
        pre, event.collateral_asset, event.debt_asset, event.debt_to_cover
    )
    if _matches(first, event):
        return first
    retry = v3.simulate_liquidation(pre, event.collateral_asset, event.debt_asset, MAX_ASK)
    return retry if _matches(retry, event) else first


def build_waterfall(pre: PositionState, event: LiquidationEvent) -> Waterfall:
    collateral = pre.reserve(event.collateral_asset)
    debt = pre.reserve(event.debt_asset)

    # Replaying the event's own repayment isolates the split rules from the close
    # factor: any mismatch here is a rounding/state bug, not a policy question.
    outcome = replay_actual(pre, event)

    # Use the event's numbers for the payout; the engine only supplies the fee split.
    seized = event.liquidated_collateral_amount + outcome.protocol_fee
    seized_base = _value(seized, collateral)
    debt_base = _value(event.debt_to_cover, debt)
    bonus_base = seized_base - debt_base
    fee_base = _value(outcome.protocol_fee, collateral)

    return Waterfall(
        debt_repaid=event.debt_to_cover,
        collateral_seized=seized,
        collateral_seized_base=seized_base,
        bonus_base=bonus_base,
        protocol_fee_base=fee_base,
        liquidator_bonus_base=bonus_base - fee_base,
        protocol_fee=outcome.protocol_fee,
        engine_matches_event=_matches(outcome, event),
    )


def build_excess(pre: PositionState, event: LiquidationEvent, waterfall: Waterfall) -> Excess:
    collateral = pre.reserve(event.collateral_asset)
    debt = pre.reserve(event.debt_asset)
    minimum = minimum_liquidation(pre, event.collateral_asset, event.debt_asset)

    actual = replay_actual(pre, event)
    actual_hf = v3.calculate_account_data(v3.apply_liquidation(pre, actual)).health_factor

    excess_debt = max(event.debt_to_cover - minimum.debt_to_cover, 0)
    excess_collateral = max(waterfall.collateral_seized - minimum.outcome.collateral_seized, 0)
    min_bonus_base = _value(minimum.outcome.collateral_seized, collateral) - _value(
        minimum.outcome.debt_to_liquidate, debt
    )

    return Excess(
        minimum=minimum,
        excess_debt=excess_debt,
        excess_collateral=excess_collateral,
        excess_collateral_base=_value(excess_collateral, collateral),
        excess_bonus_base=max(waterfall.bonus_base - min_bonus_base, 0),
        actual_hf_after=actual_hf,
        minimum_hf_after=minimum.resulting_health_factor,
        over_liquidation_ratio=(
            event.debt_to_cover / minimum.debt_to_cover if minimum.debt_to_cover else float("inf")
        ),
    )


def explain(pre: PositionState, event: LiquidationEvent) -> Explanation:
    waterfall = build_waterfall(pre, event)
    return Explanation(
        event=event,
        health_factor_before=v3.calculate_account_data(pre).health_factor,
        waterfall=waterfall,
        excess=build_excess(pre, event, waterfall),
    )
