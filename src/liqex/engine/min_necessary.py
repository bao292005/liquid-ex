"""The minimum liquidation that would have restored solvency.

This is the yardstick the whole project measures against. The question is not
"what did the liquidator do" but "what was the smallest repayment that would have
brought this position back to a health factor of 1.0", ignoring the close factor.
The gap between the two is over-liquidation: value the borrower lost without any
corresponding protection of the protocol.

The answer is found analytically, then tightened by bisection against the exact
contract rules, because the closed form ignores integer rounding and the balance
caps inside ``_calculateAvailableCollateralToLiquidate``.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.engine.math import PERCENTAGE_FACTOR, WAD
from liqex.engine.types import AccountData, LiquidationOutcome, PositionState
from liqex.engine.v3_rules import (
    MAX_UINT256,
    a_token_balance,
    apply_liquidation,
    available_collateral_to_liquidate,
    calculate_account_data,
    effective_liquidation_bonus,
    effective_liquidation_threshold,
    variable_debt_balance,
)


@dataclass(frozen=True)
class MinimumLiquidation:
    debt_to_cover: int
    """Smallest repayment (debt-asset units) that reaches the target health factor."""
    outcome: LiquidationOutcome
    resulting_health_factor: int
    reachable: bool
    """False when seizing *all* of this collateral still leaves the position unhealthy."""
    note: str = ""


def analytic_min_debt_to_cover(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    target_health_factor: int = WAD,
    account: AccountData | None = None,
) -> int:
    """Closed-form seed for the minimum repayment.

    Let ``v`` be the repayment measured in base currency. Repaying it removes ``v``
    from total debt and removes ``v * bonus * LT_collateral`` from the
    threshold-weighted collateral, so for a target ratio ``k``::

        WT - v*b*L = k * (TD - v)
        v = (k*TD - WT) / (k - b*L)

    where ``WT`` is the threshold-weighted collateral, ``TD`` total debt, ``b`` the
    liquidation bonus and ``L`` the collateral's liquidation threshold. The
    denominator stays positive because the protocol enforces ``b * L < 1``.
    """
    account = account or calculate_account_data(position)
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)

    bonus = effective_liquidation_bonus(position, collateral)
    threshold = effective_liquidation_threshold(position, collateral)

    # Work in units of (base currency * PERCENTAGE_FACTOR) to stay in integers.
    weighted_threshold = account.avg_liquidation_threshold * account.total_collateral_base
    total_debt = account.total_debt_base
    k = target_health_factor * PERCENTAGE_FACTOR // WAD

    numerator = k * total_debt - weighted_threshold
    denominator = k * PERCENTAGE_FACTOR - bonus * threshold
    if numerator <= 0 or denominator <= 0:
        return 0

    value_base = -(-(numerator * PERCENTAGE_FACTOR) // denominator)  # ceil
    return -(-(value_base * debt.asset_unit) // debt.price)  # ceil into debt units


def minimum_liquidation(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    target_health_factor: int = WAD,
    account: AccountData | None = None,
) -> MinimumLiquidation:
    """Smallest ``debt_to_cover`` reaching ``target_health_factor``, close factor ignored.

    The close factor is deliberately bypassed: the point of the comparison is to
    show what the protocol's own solvency requirement demanded, independent of the
    policy choice that is under examination.
    """
    account = account or calculate_account_data(position)
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)

    if account.health_factor >= target_health_factor:
        return MinimumLiquidation(
            debt_to_cover=0,
            outcome=_outcome_for(position, collateral_asset, debt_asset, 0),
            resulting_health_factor=account.health_factor,
            reachable=True,
            note="Already at or above the target health factor; no liquidation was needed.",
        )

    # Upper bound: the most this collateral/debt pair can absorb.
    max_debt = variable_debt_balance(debt)
    _, debt_for_all_collateral, _ = available_collateral_to_liquidate(
        collateral,
        debt,
        MAX_UINT256 // (collateral.price * max(debt.asset_unit, 1) + 1),
        a_token_balance(collateral),
        effective_liquidation_bonus(position, collateral),
    )
    hi = min(max_debt, max(debt_for_all_collateral, 1))

    if _health_after(position, collateral_asset, debt_asset, hi) < target_health_factor:
        return MinimumLiquidation(
            debt_to_cover=hi,
            outcome=_outcome_for(position, collateral_asset, debt_asset, hi),
            resulting_health_factor=_health_after(position, collateral_asset, debt_asset, hi),
            reachable=False,
            note=(
                "Even liquidating this entire collateral/debt pair cannot restore the target "
                "health factor, so no single call was sufficient."
            ),
        )

    seed = analytic_min_debt_to_cover(
        position, collateral_asset, debt_asset, target_health_factor, account
    )
    lo = 0
    if (
        0 < seed <= hi
        and _health_after(position, collateral_asset, debt_asset, seed) >= target_health_factor
    ):
        hi = seed  # the closed form already satisfies the target; tighten downward
    else:
        lo = min(seed, hi)

    # Monotone in debt_to_cover, so plain bisection on the exact rules is valid.
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if _health_after(position, collateral_asset, debt_asset, mid) >= target_health_factor:
            hi = mid
        else:
            lo = mid

    return MinimumLiquidation(
        debt_to_cover=hi,
        outcome=_outcome_for(position, collateral_asset, debt_asset, hi),
        resulting_health_factor=_health_after(position, collateral_asset, debt_asset, hi),
        reachable=True,
    )


def _outcome_for(
    position: PositionState, collateral_asset: str, debt_asset: str, debt_to_cover: int
) -> LiquidationOutcome:
    """Collateral/fee split for a repayment, with the close factor cap removed.

    Reuses the real ``_calculateAvailableCollateralToLiquidate`` so the counterfactual
    pays the same bonus and protocol fee the borrower would actually have paid.
    """
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)
    bonus = effective_liquidation_bonus(position, collateral)

    to_liquidator, actual_debt, fee = available_collateral_to_liquidate(
        collateral, debt, debt_to_cover, a_token_balance(collateral), bonus
    )
    return LiquidationOutcome(
        collateral_asset=collateral.asset,
        debt_asset=debt.asset,
        debt_to_liquidate=actual_debt,
        collateral_to_liquidator=to_liquidator,
        protocol_fee=fee,
        liquidation_bonus=bonus,
        close_factor_capped=False,
        notes=("Minimum-necessary baseline: close factor intentionally not applied.",),
    )


def _health_after(
    position: PositionState, collateral_asset: str, debt_asset: str, debt_to_cover: int
) -> int:
    outcome = _outcome_for(position, collateral_asset, debt_asset, debt_to_cover)
    return calculate_account_data(
        apply_liquidation(position, outcome, burn_bad_debt=False)
    ).health_factor
