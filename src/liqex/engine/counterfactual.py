"""Replay a V3 liquidation under V4's rules.

Takes the position exactly as it stood one block before a real V3 liquidation and
asks what V4's liquidation engine would have done to it. The output is a per-position
delta in borrower loss, which is the measurement this project exists to produce.

The comparison rests on one mapping assumption that cannot be verified from code,
only argued: that a reserve's V3 ``liquidationThreshold`` plays the same role as its
V4 ``collateralFactor``. Both weight collateral value when deciding solvency, so the
default is to carry the V3 value across (``collateral_factor_source="v3_threshold"``),
but the preset's own value can be used instead. Any published figure must report the
spread across both choices and across spoke presets rather than a single number.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from liqex.engine.math import RAY, WAD, from_ray_up
from liqex.engine.types import AccountData, LiquidationOutcome, PositionState
from liqex.engine.v3_rules import (
    a_token_balance,
    calculate_account_data,
    variable_debt_balance,
)
from liqex.engine.v4_liquidation import (
    HubPreview,
    V4LiquidationInputs,
    amount_restored,
    calculate_liquidation_amounts,
    debt_to_target_ray,
    to_value,
)
from liqex.engine.v4_rules import InfeasibleConfig, V4LiquidationConfig

MAX_UINT = 2**256 - 1


@dataclass(frozen=True)
class CounterfactualResult:
    config_label: str

    v3_outcome: LiquidationOutcome
    v4_outcome: LiquidationOutcome

    v3_collateral_seized_base: int
    v4_collateral_seized_base: int
    v3_debt_repaid_base: int
    v4_debt_repaid_base: int

    v3_bonus_bps: int
    v4_bonus_bps: int
    health_factor: int
    notes: tuple[str, ...] = ()

    @property
    def borrower_loss_v3_base(self) -> int:
        """Collateral value lost in excess of the debt relief received."""
        return self.v3_collateral_seized_base - self.v3_debt_repaid_base

    @property
    def borrower_loss_v4_base(self) -> int:
        return self.v4_collateral_seized_base - self.v4_debt_repaid_base

    @property
    def loss_delta_base(self) -> int:
        """Positive means V4 would have cost the borrower less."""
        return self.borrower_loss_v3_base - self.borrower_loss_v4_base

    @property
    def v4_is_worse(self) -> bool:
        """The case that must not be hidden: V4's dynamic bonus overshooting V3's flat one."""
        return self.loss_delta_base < 0

    @property
    def debt_repaid_ratio(self) -> float:
        if self.v3_debt_repaid_base == 0:
            return float("nan")
        return self.v4_debt_repaid_base / self.v3_debt_repaid_base


def resolve_config(
    position: PositionState,
    collateral_asset: str,
    preset: V4LiquidationConfig,
    collateral_factor_source: str = "v3_threshold",
) -> V4LiquidationConfig:
    """Pick the ``collateralFactor`` used for the counterfactual.

    ``"v3_threshold"`` carries the position's own V3 liquidation threshold across, so
    the only thing that changes between the two worlds is the liquidation *policy*.
    ``"preset"`` keeps the spoke's configured value, which also changes how much
    collateral counts toward solvency.
    """
    if collateral_factor_source == "preset":
        return preset
    if collateral_factor_source != "v3_threshold":
        raise ValueError(f"unknown collateral_factor_source: {collateral_factor_source}")

    from liqex.engine.v3_rules import effective_liquidation_threshold

    threshold = effective_liquidation_threshold(position, position.reserve(collateral_asset))
    return replace(preset, collateral_factor=threshold, label=f"{preset.label} / V3 LT")


_IDENTITY_HUB = HubPreview(lambda x: x, lambda x: x, lambda x: x)
"""A V3 position has no hub shares: aToken balance and variable debt stand in 1:1."""


def simulate_v4_liquidation(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    config: V4LiquidationConfig,
    account: AccountData | None = None,
    debt_to_cover: int | None = None,
) -> LiquidationOutcome:
    """V4's liquidation accounting applied to a V3 position snapshot.

    Delegates to ``engine.v4_liquidation.calculate_liquidation_amounts``, which reproduces
    235/235 real V4 events wei-for-wei (Gate 2). The V3 snapshot is mapped onto V4 inputs
    with no premium debt, ``drawnIndex = RAY`` (variable debt balance == drawn shares) and
    an identity hub (aToken balance == supplied shares). Those are the only approximations.
    """
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)
    account = account or calculate_account_data(position)

    debt_balance = variable_debt_balance(debt)
    collateral_balance = a_token_balance(collateral)
    total_debt_value = sum(
        to_value(variable_debt_balance(r), r.decimals, r.price) for r in position.debts
    )
    inputs = V4LiquidationInputs(
        health_factor=account.health_factor,
        total_debt_value_ray=total_debt_value * RAY,
        supplied_shares=collateral_balance,
        drawn_shares=debt_balance,
        premium_debt_ray=0,
        drawn_index=RAY,
        collateral_decimals=collateral.decimals,
        debt_decimals=debt.decimals,
        collateral_price=collateral.price,
        debt_price=debt.price,
        config=config,
        debt_to_cover=MAX_UINT if debt_to_cover is None else debt_to_cover,
    )
    amounts = calculate_liquidation_amounts(inputs, _IDENTITY_HUB)
    repaid = amount_restored(amounts, RAY)
    seized = amounts.collateral_shares_to_liquidate

    notes: list[str] = []
    to_target = debt_to_target_ray(
        inputs.total_debt_value_ray,
        debt.asset_unit,
        debt.price,
        config.collateral_factor,
        amounts.liquidation_bonus,
        account.health_factor,
        config.target_health_factor,
    )
    forced_full = (
        repaid >= debt_balance
        and from_ray_up(to_target) < debt_balance
        and seized < collateral_balance
    )
    if forced_full:
        notes.append(
            "Target-health-factor sizing was bypassed: the leftover would have been "
            "below the $1,000 DUST_LIQUIDATION_THRESHOLD, so the position is closed out."
        )
    if repaid >= debt_balance:
        notes.append("V4 would also have closed the entire debt in this reserve.")

    return LiquidationOutcome(
        collateral_asset=collateral.asset,
        debt_asset=debt.asset,
        debt_to_liquidate=repaid,
        collateral_to_liquidator=amounts.collateral_shares_to_liquidator,
        protocol_fee=seized - amounts.collateral_shares_to_liquidator,
        liquidation_bonus=amounts.liquidation_bonus,
        close_factor_capped=False,
        forced_full_by_dust=forced_full,
        notes=tuple(notes),
    )


def compare(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    v3_outcome: LiquidationOutcome,
    preset: V4LiquidationConfig,
    collateral_factor_source: str = "v3_threshold",
) -> CounterfactualResult:
    """Price a real V3 outcome against its V4 counterfactual in base currency."""
    collateral = position.reserve(collateral_asset)
    debt = position.reserve(debt_asset)
    account = calculate_account_data(position)

    config = resolve_config(position, collateral_asset, preset, collateral_factor_source)
    v4_outcome = simulate_v4_liquidation(position, collateral_asset, debt_asset, config, account)

    def collateral_base(amount: int) -> int:
        return amount * collateral.price // collateral.asset_unit

    def debt_base(amount: int) -> int:
        return amount * debt.price // debt.asset_unit

    notes = list(v4_outcome.notes)
    if v3_outcome.close_factor_capped:
        notes.append("The V3 call was capped by the 50% close factor.")

    return CounterfactualResult(
        config_label=config.label,
        v3_outcome=v3_outcome,
        v4_outcome=v4_outcome,
        v3_collateral_seized_base=collateral_base(v3_outcome.collateral_seized),
        v4_collateral_seized_base=collateral_base(v4_outcome.collateral_seized),
        v3_debt_repaid_base=debt_base(v3_outcome.debt_to_liquidate),
        v4_debt_repaid_base=debt_base(v4_outcome.debt_to_liquidate),
        v3_bonus_bps=v3_outcome.liquidation_bonus,
        v4_bonus_bps=v4_outcome.liquidation_bonus,
        health_factor=account.health_factor,
        notes=tuple(notes),
    )


@dataclass(frozen=True)
class PresetSweep:
    results: tuple[CounterfactualResult, ...]
    infeasible: tuple[tuple[str, str, str], ...] = ()
    """``(preset_label, mapping_source, reason)`` for combinations V4 would reject."""

    @property
    def loss_delta_range(self) -> tuple[int, int]:
        deltas = [r.loss_delta_base for r in self.results]
        return (min(deltas), max(deltas)) if deltas else (0, 0)

    @property
    def any_worse(self) -> bool:
        return any(r.v4_is_worse for r in self.results)

    @property
    def sign_is_consistent(self) -> bool:
        """False when the conclusion flips depending on parameter choice.

        When this is false, no directional claim can be made for the position: the
        answer is an artefact of the mapping, not of the mechanism.
        """
        deltas = [r.loss_delta_base for r in self.results]
        return bool(deltas) and (all(d >= 0 for d in deltas) or all(d <= 0 for d in deltas))


def sweep_presets(
    position: PositionState,
    collateral_asset: str,
    debt_asset: str,
    v3_outcome: LiquidationOutcome,
    presets,
    sources: tuple[str, ...] = ("v3_threshold", "preset"),
) -> PresetSweep:
    """Run the counterfactual across every preset and mapping choice.

    Reporting the spread rather than one number is the honest way to handle the
    fact that the V3-to-V4 parameter mapping is a judgement call. Combinations V4
    would reject outright are recorded separately: for high-threshold collateral an
    aggressive spoke preset is not a legal configuration, which is itself a result.
    """
    results: list[CounterfactualResult] = []
    infeasible: list[tuple[str, str, str]] = []

    for preset in presets:
        for source in sources:
            try:
                results.append(
                    compare(position, collateral_asset, debt_asset, v3_outcome, preset, source)
                )
            except InfeasibleConfig as exc:
                infeasible.append((preset.label, source, str(exc)))

    return PresetSweep(results=tuple(results), infeasible=tuple(infeasible))


def classify_regime(loss_deltas: Sequence[int]) -> str:
    """Name the verdict for one position given its loss delta under every spoke.

    ``v4_better`` / ``v4_worse`` hold under *every* spoke; ``parameter_dependent`` means the
    sign flips with the spoke, so no directional claim is allowed for that position.
    """
    if not loss_deltas:
        raise ValueError("no spoke results to classify")
    if all(d >= 0 for d in loss_deltas):
        return "v4_better"
    if all(d <= 0 for d in loss_deltas):
        return "v4_worse"
    return "parameter_dependent"


def health_factor_to_float(health_factor: int) -> float:
    return health_factor / WAD
