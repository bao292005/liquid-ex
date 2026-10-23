"""Port of Aave V4 ``LiquidationLogic._calculateLiquidationAmounts`` and its callees.

Every function cites the line range in ``reference/v4_LiquidationLogic.sol``. Rounding
direction is copied verbatim; the hub share conversions are injected as callables because
they depend on chain state (``previewAddByAssets`` etc.), which keeps this module pure.

Units: ``Value`` has 26 decimals per USD (``SpokeUtils.toValue`` = ``amount * price *
10**(18 - decimals)`` with an 8-decimal oracle price), which is why
``DUST_LIQUIDATION_THRESHOLD = 1000e26``. This is NOT the 8-decimal base currency used by
``v4_rules.DUST_LIQUIDATION_THRESHOLD_BASE``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from liqex.engine.math import (
    PERCENTAGE_FACTOR,
    RAY,
    bps_to_wad,
    div_up,
    from_ray_up,
    mul_div_down,
    mul_div_up,
    round_ray_up,
    to_ray,
    to_wad,
    v4_percent_mul_up,
    v4_ray_mul_up,
)
from liqex.engine.v4_rules import V4LiquidationConfig, calculate_liquidation_bonus

DUST_LIQUIDATION_THRESHOLD = 1000 * 10**26
"""L185."""


class MustNotLeaveDust(Exception):
    """``require(debtToCover >= restored)`` failed (L684-688): the real call would revert."""


def to_value(amount: int, decimals: int, price: int) -> int:
    """``SpokeUtils.toValue``: amount * price * 10**(18 - decimals)."""
    return amount * price * 10 ** (18 - decimals)


@dataclass(frozen=True)
class HubPreview:
    """Hub share<->asset conversions for the collateral asset, at the replayed state."""

    add_by_assets: Callable[[int], int]
    add_by_shares: Callable[[int], int]
    remove_by_shares: Callable[[int], int]


@dataclass(frozen=True)
class V4LiquidationInputs:
    # position / account
    health_factor: int
    total_debt_value_ray: int
    supplied_shares: int
    drawn_shares: int
    premium_debt_ray: int
    drawn_index: int
    # market
    collateral_decimals: int
    debt_decimals: int
    collateral_price: int
    debt_price: int
    # config
    config: V4LiquidationConfig
    # call
    debt_to_cover: int
    # for premiumDelta
    premium_shares: int = 0
    premium_offset_ray: int = 0
    risk_premium: int = 0


@dataclass(frozen=True)
class V4LiquidationAmounts:
    collateral_shares_to_liquidate: int
    collateral_shares_to_liquidator: int
    drawn_shares_to_liquidate: int
    premium_debt_ray_to_liquidate: int
    liquidation_bonus: int


def debt_to_target_ray(
    total_debt_value_ray: int,
    debt_unit: int,
    debt_price: int,
    collateral_factor: int,
    liquidation_bonus: int,
    health_factor: int,
    target_health_factor: int,
) -> int:
    """``_calculateDebtToTargetHealthFactor`` (L795-813), Ceil."""
    penalty = v4_percent_mul_up(bps_to_wad(liquidation_bonus), collateral_factor)
    return mul_div_up(
        total_debt_value_ray,
        debt_unit * (target_health_factor - health_factor),
        (target_health_factor - penalty) * to_wad(debt_price),
    )


def calculate_debt_to_liquidate(i: V4LiquidationInputs, bonus: int) -> tuple[int, int]:
    """``_calculateDebtToLiquidate`` (L735-791). Returns (drawnShares, premiumDebtRay)."""
    debt_unit = 10**i.debt_decimals
    cfg = i.config
    ray_to_target = debt_to_target_ray(
        i.total_debt_value_ray,
        debt_unit,
        i.debt_price,
        cfg.collateral_factor,
        bonus,
        i.health_factor,
        cfg.target_health_factor,
    )

    premium = min(round_ray_up(ray_to_target), i.premium_debt_ray)
    if i.debt_to_cover < from_ray_up(premium):
        premium = to_ray(i.debt_to_cover)

    drawn = 0
    if premium == i.premium_debt_ray and premium < ray_to_target:
        to_target = div_up(ray_to_target - premium, i.drawn_index)
        to_cover = mul_div_down(i.debt_to_cover - from_ray_up(premium), RAY, i.drawn_index)
        drawn = min(to_target, to_cover, i.drawn_shares)

    remaining = (i.drawn_shares - drawn) * i.drawn_index + i.premium_debt_ray - premium
    leaves_dust = drawn < i.drawn_shares and to_value(
        remaining, i.debt_decimals, i.debt_price
    ) < to_ray(DUST_LIQUIDATION_THRESHOLD)
    if leaves_dust:
        drawn = i.drawn_shares
        premium = i.premium_debt_ray
    return drawn, premium


def calculate_collateral_shares(
    i: V4LiquidationInputs, hub: HubPreview, drawn: int, premium: int, bonus: int
) -> int:
    """``_calculateCollateralToLiquidate`` (L707-729): Floor, then hub previewAddByAssets."""
    debt_ray = drawn * i.drawn_index + premium
    collateral = mul_div_down(
        debt_ray,
        i.debt_price * 10**i.collateral_decimals * bonus,
        10**i.debt_decimals * i.collateral_price * PERCENTAGE_FACTOR * RAY,
    )
    return hub.add_by_assets(collateral)


def calculate_liquidation_amounts(i: V4LiquidationInputs, hub: HubPreview) -> V4LiquidationAmounts:
    """``_calculateLiquidationAmounts`` (L563-703)."""
    debt_unit = 10**i.debt_decimals
    collateral_unit = 10**i.collateral_decimals
    cfg = i.config

    bonus = calculate_liquidation_bonus(cfg, i.health_factor)
    drawn, premium = calculate_debt_to_liquidate(i, bonus)
    shares = calculate_collateral_shares(i, hub, drawn, premium, bonus)

    leaves_collateral_dust = False
    if shares < i.supplied_shares:
        remaining = hub.remove_by_shares(i.supplied_shares - shares)
        leaves_collateral_dust = (
            to_value(remaining, i.collateral_decimals, i.collateral_price)
            < DUST_LIQUIDATION_THRESHOLD
        )

    if shares > i.supplied_shares or (leaves_collateral_dust and drawn < i.drawn_shares):
        shares = i.supplied_shares
        debt_ray = mul_div_up(
            hub.add_by_shares(shares),
            i.collateral_price * debt_unit * PERCENTAGE_FACTOR * RAY,
            i.debt_price * collateral_unit * bonus,
        )
        if debt_ray <= i.premium_debt_ray:
            premium = min(round_ray_up(debt_ray), i.premium_debt_ray)
            drawn = 0
        else:
            premium = i.premium_debt_ray
            drawn = div_up(debt_ray - premium, i.drawn_index)
            if drawn > i.drawn_shares:
                drawn = i.drawn_shares
                shares = min(
                    calculate_collateral_shares(i, hub, drawn, premium, bonus),
                    i.supplied_shares,
                )

    restored = v4_ray_mul_up(drawn, i.drawn_index) + from_ray_up(premium)
    if i.debt_to_cover < restored:
        raise MustNotLeaveDust(f"debtToCover {i.debt_to_cover} < restored {restored}")

    fee = mul_div_up(
        shares,
        cfg.liquidation_fee * (bonus - PERCENTAGE_FACTOR),
        bonus * PERCENTAGE_FACTOR,
    )
    return V4LiquidationAmounts(
        collateral_shares_to_liquidate=shares,
        collateral_shares_to_liquidator=shares - fee,
        drawn_shares_to_liquidate=drawn,
        premium_debt_ray_to_liquidate=premium,
        liquidation_bonus=bonus,
    )


def amount_restored(amounts: V4LiquidationAmounts, drawn_index: int) -> int:
    """``_liquidateDebt`` L505-506: drawn.rayMulUp(index) + premium.fromRayUp()."""
    return v4_ray_mul_up(amounts.drawn_shares_to_liquidate, drawn_index) + from_ray_up(
        amounts.premium_debt_ray_to_liquidate
    )


def premium_delta(i: V4LiquidationInputs, amounts: V4LiquidationAmounts) -> tuple[int, int, int]:
    """``UserPositionUtils.calculatePremiumDelta`` (L54-81): (sharesDelta, offsetRayDelta, restored)."""
    old_premium_debt = i.premium_shares * i.drawn_index - i.premium_offset_ray
    new_shares = v4_percent_mul_up(
        i.drawn_shares - amounts.drawn_shares_to_liquidate, i.risk_premium
    )
    new_offset = new_shares * i.drawn_index - (
        old_premium_debt - amounts.premium_debt_ray_to_liquidate
    )
    return (
        new_shares - i.premium_shares,
        new_offset - i.premium_offset_ray,
        amounts.premium_debt_ray_to_liquidate,
    )


__all__ = [
    "DUST_LIQUIDATION_THRESHOLD",
    "HubPreview",
    "MustNotLeaveDust",
    "V4LiquidationAmounts",
    "V4LiquidationInputs",
    "amount_restored",
    "calculate_liquidation_amounts",
    "premium_delta",
    "to_value",
]
