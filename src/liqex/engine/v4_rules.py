"""Aave V4 liquidation rules.

Reference: ``reference/v4_LiquidationLogic.sol`` (see ``reference/PROVENANCE.md``).

V4 replaces V3's fixed close factor with two coupled mechanisms:

1. **Partial liquidation to a target health factor.** Only enough debt is repaid to
   lift the position back to ``targetHealthFactor``, rather than a flat 50%/100%.
2. **A health-factor-dependent liquidation bonus.** The bonus is interpolated
   linearly from a floor at ``HF = 1.0`` up to ``maxLiquidationBonus`` at
   ``healthFactorForMaxBonus``, Dutch-auction style.

The second mechanism is why V4 is *not* unambiguously better for borrowers: some
spokes carry a ``maxLiquidationBonus`` near 28%, far above V3's typical flat 5%.
A position that gaps straight through the threshold can lose more under V4 than it
would have under V3. Measuring which effect dominates, per position, is the point
of this project.

Two verification notes:

* ``collateralFactor`` is read from ``params.collateralDynConfig.collateralFactor``
  at ``LiquidationLogic`` L387, i.e. it belongs to the specific collateral reserve
  being seized, not an aggregate over the position.
* The exact scaling of the contract's ``totalDebtValueRay`` lives in V4's account-data
  library, which is not vendored here. :func:`debt_to_target_health_factor` therefore
  implements the *same algebra* in explicit base-currency units rather than copying
  the contract's mixed RAY/WAD expression verbatim. That helper is superseded by
  ``engine/v4_liquidation.py`` (verbatim port, Gate 2 exact) for all simulation.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.engine.math import (
    HEALTH_FACTOR_LIQUIDATION_THRESHOLD,
    PERCENTAGE_FACTOR,
    WAD,
    bps_to_wad,
    mul_div_down,
    mul_div_up,
    v4_percent_mul_down,
    v4_percent_mul_up,
)

DUST_LIQUIDATION_THRESHOLD_BASE = 1000 * 10**8
"""``DUST_LIQUIDATION_THRESHOLD`` ($1,000), expressed in 8-decimal base currency.

The contract stores this as ``1000e26`` in its own internal scale; converted here so
it can be compared against base-currency values alongside the V3 code path.
"""


class InfeasibleConfig(ValueError):
    """The parameter combination is one V4 would reject at configuration time.

    Most often this is ``maxLiquidationBonus * collateralFactor >= 1``, which the
    contract forbids because it makes the target-health-factor solve diverge. It
    matters for the counterfactual: carrying a V3 reserve's liquidation threshold
    across as the V4 collateral factor can land outside the legal region, so an
    aggressive spoke preset is simply not available for high-threshold collateral.
    Such cases must be counted and reported, not silently dropped.
    """


def max_feasible_bonus(collateral_factor: int) -> int:
    """Largest ``maxLiquidationBonus`` (bps) legal for a given collateral factor."""
    return (PERCENTAGE_FACTOR * PERCENTAGE_FACTOR) // collateral_factor


@dataclass(frozen=True)
class V4LiquidationConfig:
    """Liquidation parameters for one spoke / collateral reserve pair.

    Spoke-wide: ``target_health_factor``, ``liquidation_bonus_factor``,
    ``health_factor_for_max_bonus``. Per-reserve: ``max_liquidation_bonus``,
    ``collateral_factor``, ``liquidation_fee``.
    """

    target_health_factor: int
    """WAD, always >= 1e18."""
    health_factor_for_max_bonus: int
    """WAD, always < 1e18."""
    liquidation_bonus_factor: int
    """bps; the share of the max bonus that applies at HF = 1.0."""
    max_liquidation_bonus: int
    """bps offset by PERCENTAGE_FACTOR: 11800 means a 18% maximum bonus."""
    collateral_factor: int
    """bps, from the collateral reserve's dynamic config."""
    liquidation_fee: int = 0
    """bps of the bonus taken by the protocol."""
    label: str = ""

    def __post_init__(self) -> None:
        if self.target_health_factor < HEALTH_FACTOR_LIQUIDATION_THRESHOLD:
            raise ValueError("targetHealthFactor must be >= 1e18")
        if self.health_factor_for_max_bonus >= HEALTH_FACTOR_LIQUIDATION_THRESHOLD:
            raise ValueError("healthFactorForMaxBonus must be < 1e18")
        if self.max_liquidation_bonus < PERCENTAGE_FACTOR:
            raise ValueError("maxLiquidationBonus must be >= 10000 bps")
        # _validateDynamicReserveConfig enforces this; without it debt_to_target's
        # denominator can go non-positive and the maths stops meaning anything.
        penalty = v4_percent_mul_up(bps_to_wad(self.max_liquidation_bonus), self.collateral_factor)
        if penalty >= WAD:
            raise InfeasibleConfig(
                "maxLiquidationBonus * collateralFactor must stay below 100%: got "
                f"{penalty / WAD:.4f} from bonus={self.max_liquidation_bonus}bps and "
                f"collateralFactor={self.collateral_factor}bps "
                f"(max feasible bonus here is {max_feasible_bonus(self.collateral_factor)}bps)"
            )


class BonusUnderflow(ArithmeticError):
    """``calculateLiquidationBonus`` panics instead of clamping above HF = 1.0.

    ``HEALTH_FACTOR_LIQUIDATION_THRESHOLD - healthFactor`` is unchecked-free
    Solidity 0.8 arithmetic, so a health factor above 1e18 reverts with panic
    0x11 rather than returning the minimum bonus. Verified against the deployed
    spokes: ``getLiquidationBonus(reserveId, user, 1.2e18)`` reverts.

    In the liquidation path this is unreachable because the caller has already
    required HF < 1e18. It is modelled faithfully anyway: an unreachable revert in
    the bonus interpolation is precisely the failure mode that deadlocked the
    rsETH reserve, so the port must not paper over it.
    """


def calculate_liquidation_bonus(config: V4LiquidationConfig, health_factor: int) -> int:
    """``LiquidationLogic.calculateLiquidationBonus`` (L312-333).

    Linear interpolation from ``maxLiquidationBonus`` at ``healthFactorForMaxBonus``
    down to a floor reached exactly at ``HF = 1.0``. There is no upper clamp.
    """
    if health_factor <= config.health_factor_for_max_bonus:
        return config.max_liquidation_bonus

    if health_factor > HEALTH_FACTOR_LIQUIDATION_THRESHOLD:
        raise BonusUnderflow(
            f"health factor {health_factor} exceeds 1e18; the contract panics here"
        )

    min_bonus = (
        v4_percent_mul_down(
            config.max_liquidation_bonus - PERCENTAGE_FACTOR, config.liquidation_bonus_factor
        )
        + PERCENTAGE_FACTOR
    )

    return min_bonus + mul_div_down(
        config.max_liquidation_bonus - min_bonus,
        HEALTH_FACTOR_LIQUIDATION_THRESHOLD - health_factor,
        HEALTH_FACTOR_LIQUIDATION_THRESHOLD - config.health_factor_for_max_bonus,
    )


def min_liquidation_bonus(config: V4LiquidationConfig) -> int:
    """Bonus a liquidator earns at exactly the liquidation threshold."""
    return (
        v4_percent_mul_down(
            config.max_liquidation_bonus - PERCENTAGE_FACTOR, config.liquidation_bonus_factor
        )
        + PERCENTAGE_FACTOR
    )


def liquidation_penalty(config: V4LiquidationConfig, liquidation_bonus: int) -> int:
    """``bpsToWad(bonus).percentMulUp(collateralFactor)``, in WAD.

    This is how much threshold-weighted collateral value is destroyed per unit of
    debt repaid, and it is what makes the target-health-factor solve converge.
    """
    return v4_percent_mul_up(bps_to_wad(liquidation_bonus), config.collateral_factor)


def debt_to_target_health_factor(
    config: V4LiquidationConfig,
    liquidation_bonus: int,
    health_factor: int,
    total_debt_base: int,
    debt_asset_price: int,
    debt_asset_unit: int,
) -> int:
    """Debt to repay to restore ``target_health_factor``, in debt-asset units.

    ``LiquidationLogic._calculateDebtToTargetHealthFactor`` (L795-818), re-expressed
    in base-currency units::

        debt_base = total_debt_base * (THF - HF) / (THF - liquidationPenalty)
        debt_units = debt_base * debt_asset_unit / debt_asset_price

    Both the contract and this version round up, so the result always reaches the
    target rather than landing a wei short of it.
    """
    if health_factor >= config.target_health_factor:
        return 0

    penalty = liquidation_penalty(config, liquidation_bonus)
    denominator = config.target_health_factor - penalty
    if denominator <= 0:
        raise ValueError("liquidationPenalty >= targetHealthFactor: config is invalid")

    debt_base = mul_div_up(
        total_debt_base, config.target_health_factor - health_factor, denominator
    )
    return mul_div_up(debt_base, debt_asset_unit, debt_asset_price)


def leaves_dust(remaining_base: int) -> bool:
    """A non-zero remainder below $1,000 forces the position to be closed out fully."""
    return 0 < remaining_base < DUST_LIQUIDATION_THRESHOLD_BASE


# --------------------------------------------------------------------------
# Live mainnet spoke configurations
# --------------------------------------------------------------------------
#
# Read from the deployed spokes at Ethereum block 26,170,919 (2026-10-12) via
# ``liqex.ingest.v4_params``; the full dump lives in ``data/v4_params.json``.
# These replace the indicative ranges from the governance discussion, which turned
# out not to describe anything that shipped: no live reserve carries a max bonus
# above 8.33%, against the 18%-28% that was debated.
#
# Two production facts matter more than the headline mechanism:
#
# * ``liquidationBonusFactor`` is 9000-10000 on every live spoke, so the minimum
#   bonus sits within half a percentage point of the maximum. V4's dynamic,
#   Dutch-auction bonus is effectively **flat in production**.
# * ``targetHealthFactor`` is far above the debated 1.02-1.14 range: 1.174 on
#   BlueChip, 1.24 on Main. A high target makes V4 repay *more* than V3's 50%
#   close factor would allow at mild distress.
#
# Use :func:`liqex.ingest.v4_params.read_all_spokes` for current values; these
# constants exist so tests and the counterfactual have a pinned, reproducible set.

BLUECHIP_WETH = V4LiquidationConfig(
    target_health_factor=1_174 * 10**15,  # 1.174
    health_factor_for_max_bonus=90 * 10**16,  # 0.90
    liquidation_bonus_factor=9_000,
    max_liquidation_bonus=10_444,  # 4.44%, below V3's flat 5%
    collateral_factor=8_600,
    liquidation_fee=1_000,
    label="BlueChip/WETH @26170919",
)

MAIN_WETH = V4LiquidationConfig(
    target_health_factor=1_240 * 10**15,  # 1.24
    health_factor_for_max_bonus=90 * 10**16,  # 0.90
    liquidation_bonus_factor=9_000,
    max_liquidation_bonus=10_555,  # 5.55%, above V3's flat 5%
    collateral_factor=8_300,
    liquidation_fee=1_000,
    label="Main/WETH @26170919",
)

LIDO_E_WSTETH = V4LiquidationConfig(
    target_health_factor=1_0137 * 10**14,  # 1.0137
    health_factor_for_max_bonus=99 * 10**16,  # 0.99
    liquidation_bonus_factor=10_000,  # bonus is exactly flat
    max_liquidation_bonus=10_100,  # 1.00%
    collateral_factor=9_550,
    liquidation_fee=1_000,
    label="LidoE/wstETH @26170919",
)
"""The gentlest live configuration: a 1% flat bonus and a target barely above 1.0."""

LIVE_SPOKE_CONFIGS = (BLUECHIP_WETH, MAIN_WETH, LIDO_E_WSTETH)
"""A spread that brackets the live parameter space for ETH-collateral positions.

The bonus straddles V3's flat 5% (4.44% / 5.55%) and the target health factor
spans 1.0137 to 1.24, which is the axis that actually moves the result.
"""
