"""Aave V3 liquidation rules, ported line-for-line from the deployed contracts.

Reference: ``reference/v3_LiquidationLogic.sol``, ``reference/v3_GenericLogic.sol``,
``reference/v3_TokenMath.sol`` (see ``reference/PROVENANCE.md`` for hashes).

Three rounding choices here are load-bearing and easy to get wrong:

* aToken balances use ``rayMulFloor``, variable debt uses ``rayMulCeil``
  (``TokenMath.getATokenBalance`` / ``getVTokenBalance``) - the protocol always
  rounds against the user.
* collateral value floors, debt value ceils (``GenericLogic`` lines 229 and 255).
* the health factor divides with half-up ``wadDiv`` *then* integer-divides by
  ``PERCENTAGE_FACTOR`` (``GenericLogic`` line 164), which is not the same as one
  combined division.
"""

from __future__ import annotations

from dataclasses import replace

from liqex.engine.math import (
    PERCENTAGE_FACTOR,
    mul_div_up,
    v3_percent_div,
    v3_percent_div_ceil,
    v3_percent_mul,
    v3_ray_div_ceil,
    v3_ray_div_floor,
    v3_ray_mul_ceil,
    v3_ray_mul_floor,
    v3_wad_div,
)
from liqex.engine.types import AccountData, LiquidationOutcome, PositionState, ReserveState

MAX_UINT256 = 2**256 - 1

# LiquidationLogic.sol L43-64
DEFAULT_LIQUIDATION_CLOSE_FACTOR = 5_000
CLOSE_FACTOR_HF_THRESHOLD = 95 * 10**16  # 0.95e18
MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD = 2000 * 10**8  # $2,000
MIN_LEFTOVER_BASE = MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD // 2  # $1,000


# --------------------------------------------------------------------------
# Balances and valuation
# --------------------------------------------------------------------------


def a_token_balance(reserve: ReserveState) -> int:
    """``TokenMath.getATokenBalance``: scaled * index, floored."""
    return v3_ray_mul_floor(reserve.scaled_a_token_balance, reserve.normalized_income)


def variable_debt_balance(reserve: ReserveState) -> int:
    """``TokenMath.getVTokenBalance``: scaled * index, ceiled."""
    return v3_ray_mul_ceil(reserve.scaled_variable_debt, reserve.normalized_debt)


def collateral_in_base(reserve: ReserveState) -> int:
    """``GenericLogic._getUserBalanceInBaseCurrency`` - floor division."""
    return a_token_balance(reserve) * reserve.price // reserve.asset_unit


def debt_in_base(reserve: ReserveState) -> int:
    """``GenericLogic._getUserDebtInBaseCurrency`` - ``mulDivCeil``."""
    return mul_div_up(variable_debt_balance(reserve), reserve.price, reserve.asset_unit)


def effective_liquidation_threshold(position: PositionState, reserve: ReserveState) -> int:
    """eMode threshold applies only to reserves inside the category's collateral bitmap."""
    if position.emode.category_id != 0 and position.emode.allows_collateral(reserve.reserve_id):
        return position.emode.liquidation_threshold
    return reserve.liquidation_threshold


def effective_ltv(position: PositionState, reserve: ReserveState) -> int:
    if position.emode.category_id != 0 and position.emode.allows_collateral(reserve.reserve_id):
        return position.emode.ltv
    return reserve.ltv


def effective_liquidation_bonus(position: PositionState, collateral: ReserveState) -> int:
    """``LiquidationLogic`` L226-239: eMode bonus wins when the collateral is in the bitmap."""
    if position.emode.category_id != 0 and position.emode.allows_collateral(collateral.reserve_id):
        return position.emode.liquidation_bonus
    return collateral.liquidation_bonus


# --------------------------------------------------------------------------
# Account data / health factor
# --------------------------------------------------------------------------


def calculate_account_data(position: PositionState) -> AccountData:
    """Port of ``GenericLogic.calculateUserAccountData``.

    Validated against ``pool.getUserAccountData`` at the same block (Gate 1).
    """
    total_collateral = 0
    total_debt = 0
    weighted_ltv = 0
    weighted_threshold = 0
    has_zero_ltv_collateral = False

    for reserve in position.reserves:
        if reserve.used_as_collateral:
            value = collateral_in_base(reserve)
            total_collateral += value

            ltv = effective_ltv(position, reserve)
            if ltv == 0:
                has_zero_ltv_collateral = True
            else:
                weighted_ltv += value * ltv

            weighted_threshold += value * effective_liquidation_threshold(position, reserve)

        if reserve.is_borrowed:
            total_debt += debt_in_base(reserve)

    if total_debt == 0:
        health_factor = MAX_UINT256
    else:
        # GenericLogic L164: half-up wadDiv first, then truncate the bps scale.
        health_factor = v3_wad_div(weighted_threshold, total_debt) // PERCENTAGE_FACTOR

    return AccountData(
        total_collateral_base=total_collateral,
        total_debt_base=total_debt,
        avg_ltv=weighted_ltv // total_collateral if total_collateral else 0,
        avg_liquidation_threshold=weighted_threshold // total_collateral if total_collateral else 0,
        health_factor=health_factor,
        has_zero_ltv_collateral=has_zero_ltv_collateral,
    )


# --------------------------------------------------------------------------
# Close factor
# --------------------------------------------------------------------------


def max_liquidatable_debt(
    position: PositionState,
    collateral: ReserveState,
    debt: ReserveState,
    account: AccountData | None = None,
) -> tuple[int, bool]:
    """``LiquidationLogic`` L258-278. Returns ``(max_debt, close_factor_capped)``.

    Two details that are commonly misreported: the $2,000 thresholds are evaluated
    against *this reserve pair's* collateral and debt, not the whole position, while
    the 50% itself is taken against the user's *total* debt across all reserves
    (the v3.3 change). So a user with one large debt reserve and several small ones
    can have more than 50% of that reserve repaid in a single call.
    """
    account = account or calculate_account_data(position)

    borrower_reserve_debt = variable_debt_balance(debt)
    reserve_debt_base = debt_in_base(debt)
    reserve_collateral_base = collateral_in_base(collateral)

    if not (
        reserve_collateral_base >= MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD
        and reserve_debt_base >= MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD
        and account.health_factor > CLOSE_FACTOR_HF_THRESHOLD
    ):
        return borrower_reserve_debt, False

    default_liquidatable_base = v3_percent_mul(
        account.total_debt_base, DEFAULT_LIQUIDATION_CLOSE_FACTOR
    )
    if reserve_debt_base <= default_liquidatable_base:
        return borrower_reserve_debt, False

    capped = default_liquidatable_base * debt.asset_unit // debt.price
    return capped, True


# --------------------------------------------------------------------------
# Collateral / fee split
# --------------------------------------------------------------------------


def available_collateral_to_liquidate(
    collateral: ReserveState,
    debt: ReserveState,
    debt_to_cover: int,
    borrower_collateral_balance: int,
    liquidation_bonus: int,
) -> tuple[int, int, int]:
    """``LiquidationLogic._calculateAvailableCollateralToLiquidate``.

    Follows the *deployed* mainnet library (solc 0.8.27, ``reference/
    v3_deployed_LiquidationLogic.sol``), not the ``main`` branch: the deployed code uses
    legacy half-up ``percentMul`` / ``percentDiv`` for the collateral amount, bonus split
    and protocol fee, and only ``percentDivCeil`` for ``debtAmountNeeded``. Verified
    wei-exact against a real ``LiquidationCall`` event.

    Returns ``(collateral_to_liquidator, debt_amount_needed, protocol_fee)``.
    """
    base_collateral = (debt.price * debt_to_cover * collateral.asset_unit) // (
        collateral.price * debt.asset_unit
    )
    max_collateral = v3_percent_mul(base_collateral, liquidation_bonus)

    if max_collateral > borrower_collateral_balance:
        collateral_amount = borrower_collateral_balance
        debt_amount_needed = v3_percent_div_ceil(
            (collateral.price * collateral_amount * debt.asset_unit)
            // (debt.price * collateral.asset_unit),
            liquidation_bonus,
        )
    else:
        collateral_amount = max_collateral
        debt_amount_needed = debt_to_cover

    protocol_fee = 0
    if collateral.liquidation_protocol_fee != 0:
        bonus_collateral = collateral_amount - v3_percent_div(collateral_amount, liquidation_bonus)
        protocol_fee = v3_percent_mul(bonus_collateral, collateral.liquidation_protocol_fee)
        collateral_amount -= protocol_fee

    return collateral_amount, debt_amount_needed, protocol_fee


def leaves_forbidden_dust(
    collateral: ReserveState,
    debt: ReserveState,
    borrower_reserve_debt: int,
    borrower_collateral_balance: int,
    actual_debt: int,
    collateral_to_liquidator: int,
    protocol_fee: int,
) -> bool:
    """``LiquidationLogic`` L299-325: would this call revert with ``MustNotLeaveDust``?

    Only applies when the call clears neither the whole debt nor the whole collateral.
    """
    seized = collateral_to_liquidator + protocol_fee
    if not (actual_debt < borrower_reserve_debt and seized < borrower_collateral_balance):
        return False

    debt_left_ok = (
        mul_div_up(borrower_reserve_debt - actual_debt, debt.price, debt.asset_unit)
        >= MIN_LEFTOVER_BASE
    )
    collateral_left_ok = (
        (borrower_collateral_balance - seized) * collateral.price // collateral.asset_unit
    ) >= MIN_LEFTOVER_BASE

    return not (debt_left_ok and collateral_left_ok)


# --------------------------------------------------------------------------
# Full simulation
# --------------------------------------------------------------------------


def simulate_liquidation(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    debt_to_cover: int,
    account: AccountData | None = None,
) -> LiquidationOutcome:
    """Run ``executeLiquidationCall``'s accounting for a given ``debt_to_cover``.

    ``debt_to_cover`` may be ``2**256-1`` to mean "as much as the rules allow",
    which is what liquidator bots normally pass.
    """
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)
    account = account or calculate_account_data(position)

    bonus = effective_liquidation_bonus(position, collateral)
    borrower_collateral_balance = a_token_balance(collateral)
    borrower_reserve_debt = variable_debt_balance(debt)

    max_debt, capped = max_liquidatable_debt(position, collateral, debt, account)
    actual_debt = min(debt_to_cover, max_debt)

    to_liquidator, actual_debt, protocol_fee = available_collateral_to_liquidate(
        collateral, debt, actual_debt, borrower_collateral_balance, bonus
    )

    notes: list[str] = []
    dust = leaves_forbidden_dust(
        collateral,
        debt,
        borrower_reserve_debt,
        borrower_collateral_balance,
        actual_debt,
        to_liquidator,
        protocol_fee,
    )
    if dust:
        notes.append(
            "This amount would revert with MustNotLeaveDust: the leftover debt or "
            "collateral would sit below the $1,000 MIN_LEFTOVER_BASE floor."
        )

    return LiquidationOutcome(
        collateral_asset=collateral.asset,
        debt_asset=debt.asset,
        debt_to_liquidate=actual_debt,
        collateral_to_liquidator=to_liquidator,
        protocol_fee=protocol_fee,
        liquidation_bonus=bonus,
        close_factor_capped=capped,
        forced_full_by_dust=dust,
        notes=tuple(notes),
    )


def is_liquidatable(account: AccountData) -> bool:
    return account.health_factor < 10**18


def leaves_no_collateral(position: PositionState, outcome: LiquidationOutcome) -> bool:
    """``hasNoCollateralLeft`` (deployed ``LiquidationLogic`` L340-341).

    True when the value of the collateral taken, fee included and floored in base currency,
    equals the user's whole collateral value. The pool then burns *all* of the user's debt in
    every borrowed reserve and books the unpaid part as protocol deficit (bad debt).
    """
    collateral = position.reserve(outcome.collateral_asset)
    seized_base = outcome.collateral_seized * collateral.price // collateral.asset_unit
    return calculate_account_data(position).total_collateral_base == seized_base


def written_off_debt_base(position: PositionState, outcome: LiquidationOutcome) -> int:
    """Debt (base currency) the pool writes off as deficit because no collateral is left."""
    if not leaves_no_collateral(position, outcome):
        return 0
    debt = position.reserve(outcome.debt_asset)
    repaid = mul_div_up(outcome.debt_to_liquidate, debt.price, debt.asset_unit)
    return max(calculate_account_data(position).total_debt_base - repaid, 0)


def apply_liquidation(
    position: PositionState, outcome: LiquidationOutcome, *, burn_bad_debt: bool = True
) -> PositionState:
    """Return the position as it stands after ``outcome`` settles.

    When no collateral is left (:func:`leaves_no_collateral`) every debt is burned as well, as
    ``_burnBadDebt`` does on-chain; otherwise only ``outcome.debt_to_liquidate`` is repaid.
    Pass ``burn_bad_debt=False`` to ask "what does *repaying* this much do": a hypothetical
    repayment that wipes the debt as deficit has not made the position healthy.
    Not modelled: the isolation-mode ``updateIsolatedDebt`` call, which only moves the
    protocol-wide debt-ceiling counter and never changes the borrower's position.

    Burn amounts follow ``TokenMath``: aToken burns use ``rayDivCeil`` and variable
    debt burns use ``rayDivFloor``, both rounding against the borrower. Working in
    scaled space (rather than subtracting underlying amounts) keeps the post-state
    health factor reproducible to the wei.
    """
    collateral_key = outcome.collateral_asset.lower()
    debt_key = outcome.debt_asset.lower()
    wipe_all_debt = burn_bad_debt and leaves_no_collateral(position, outcome)
    updated: list[ReserveState] = []

    for reserve in position.reserves:
        scaled_a = reserve.scaled_a_token_balance
        scaled_v = reserve.scaled_variable_debt

        if reserve.asset.lower() == collateral_key:
            burn = v3_ray_div_ceil(outcome.collateral_seized, reserve.normalized_income)
            scaled_a = max(scaled_a - burn, 0)
        if wipe_all_debt:
            scaled_v = 0
        elif reserve.asset.lower() == debt_key:
            burn = v3_ray_div_floor(outcome.debt_to_liquidate, reserve.normalized_debt)
            scaled_v = max(scaled_v - burn, 0)

        updated.append(
            replace(
                reserve,
                scaled_a_token_balance=scaled_a,
                scaled_variable_debt=scaled_v,
                # The pool clears these flags once a balance hits zero, which changes
                # how the next health factor is computed.
                used_as_collateral=reserve.used_as_collateral and scaled_a > 0,
                is_borrowed=reserve.is_borrowed and scaled_v > 0,
            )
        )

    return replace(position, reserves=tuple(updated))
