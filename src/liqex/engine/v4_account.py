"""Health of one Aave V4 wallet in one spoke: price shocks, minimum rescue, liquidation outcome.

Pure integer arithmetic over a :class:`V4Position` that ``ingest/v4_position`` reads from chain.
The account maths mirrors ``Spoke._processUserAccountData`` and is the same formula the Gate 2
replay used for the 117 events whose prices came from the transaction trace. The live gate
(``scripts/v4_health_gate.py``) compares it with ``getUserAccountData`` on real wallets.

Units: ``Value`` has 26 decimals per USD, ``debt_value_ray`` is a Value times RAY, health factor
is WAD, prices have 8 decimals, collateral factors are bps.

Rescue amounts are the least amount that reaches a target HF *in this state*. They do not model
supply caps, borrow caps, frozen reserves or the wallet's token balance, and they are tied to the
block that was read: prices and interest keep moving.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from liqex.engine.math import RAY, WAD, bps_to_wad, div_up, mul_div_down
from liqex.engine.v4_liquidation import (
    HubPreview,
    MustNotLeaveDust,
    V4LiquidationInputs,
    amount_restored,
    calculate_liquidation_amounts,
    premium_delta,
    to_value,
)
from liqex.engine.v4_rules import V4LiquidationConfig

MAX_UINT = 2**256 - 1
NEUTRAL_BPS = 10_000
"""A price multiplier of 10,000 bps leaves the price unchanged."""
RISE_CAP_BPS = 100 * NEUTRAL_BPS
"""Debt prices are searched up to 100x; beyond that the answer is reported as unreachable."""
_BPS_WAD = bps_to_wad(1)


@dataclass(frozen=True)
class V4Holding:
    """One reserve of one wallet inside one spoke."""

    reserve_id: int
    symbol: str
    decimals: int
    price: int
    """Oracle price, 8 decimals."""
    collateral_factor: int
    """bps, taken at the wallet's own dynamic-config key. 0 if unused as collateral."""
    max_liquidation_bonus: int
    liquidation_fee: int
    is_collateral: bool
    is_borrowing: bool
    supplied_shares: int
    collateral_assets: int
    """``hub.previewRemoveByShares(supplied_shares)``, kept so shocks do not re-read the chain."""
    drawn_shares: int
    premium_shares: int
    premium_offset_ray: int
    drawn_index: int
    hub: HubPreview

    @property
    def unit(self) -> int:
        return 10**self.decimals

    def premium_debt_ray(self) -> int:
        return self.premium_shares * self.drawn_index - self.premium_offset_ray

    def debt_ray(self) -> int:
        return self.drawn_shares * self.drawn_index + self.premium_debt_ray()

    def value_per_unit(self) -> int:
        """Value of one smallest unit of the asset (``toValue(1, decimals, price)``)."""
        return self.price * 10 ** (18 - self.decimals)


@dataclass(frozen=True)
class V4Account:
    health_factor: int
    """WAD; ``MAX_UINT`` when there is no debt."""
    debt_value_ray: int
    collateral_value: int
    """Value of the collateral that counts (collateral factor above zero)."""
    weighted_cf_sum: int
    """sum(collateralFactor_bps * collateral Value)."""

    @property
    def has_debt(self) -> bool:
        return self.debt_value_ray > 0


@dataclass(frozen=True)
class V4Position:
    spoke: str
    user: str
    block: int
    holdings: tuple[V4Holding, ...]
    target_health_factor: int
    health_factor_for_max_bonus: int
    liquidation_bonus_factor: int
    risk_premium: int = 0
    chain: V4Account | None = None
    """What the spoke itself reported for this wallet and block; used only to verify the maths."""

    def holding(self, reserve_id: int) -> V4Holding:
        for h in self.holdings:
            if h.reserve_id == reserve_id:
                return h
        raise KeyError(f"reserve {reserve_id} is not part of {self.user} in {self.spoke}")

    @property
    def collaterals(self) -> tuple[V4Holding, ...]:
        return tuple(h for h in self.holdings if h.is_collateral)

    @property
    def debts(self) -> tuple[V4Holding, ...]:
        return tuple(h for h in self.holdings if h.is_borrowing)


def usd(value: int) -> float:
    """Value units (1e26 per USD) as a float, for display only."""
    return value / 10**26


def account(pos: V4Position) -> V4Account:
    """Port of ``Spoke._processUserAccountData`` (HF, total debt, weighted collateral)."""
    weighted = 0
    collateral_value = 0
    debt_value_ray = 0
    for h in pos.holdings:
        if h.is_collateral and h.collateral_factor > 0 and h.supplied_shares > 0:
            value = to_value(h.collateral_assets, h.decimals, h.price)
            weighted += h.collateral_factor * value
            collateral_value += value
        if h.is_borrowing:
            debt_value_ray += to_value(h.debt_ray(), h.decimals, h.price)
    hf = mul_div_down(bps_to_wad(weighted), RAY, debt_value_ray) if debt_value_ray else MAX_UINT
    return V4Account(hf, debt_value_ray, collateral_value, weighted)


def active_collateral_count(pos: V4Position) -> int:
    """Collateral reserves that really count: switched on, factor above zero, balance above zero.

    Matches the ``activeCollateralCount`` that ``getUserAccountData`` reports (297 of 297 states
    in the Gate 5 run). A reserve can be flagged as collateral and be empty, so the flag alone is
    not enough.
    """
    return sum(
        1
        for h in pos.holdings
        if h.is_collateral and h.collateral_factor > 0 and h.supplied_shares > 0
    )


def borrow_count(pos: V4Position) -> int:
    """Reserves flagged as borrowed, which is what ``getUserAccountData`` reports."""
    return sum(1 for h in pos.holdings if h.is_borrowing)


def _replace_holding(pos: V4Position, new: V4Holding) -> V4Position:
    return replace(
        pos,
        holdings=tuple(new if h.reserve_id == new.reserve_id else h for h in pos.holdings),
    )


def shocked(pos: V4Position, multipliers_bps: dict[int, int]) -> V4Position:
    """Prices of the given reserves times ``bps / 10,000``. Other reserves keep their price."""
    return replace(
        pos,
        holdings=tuple(
            replace(h, price=h.price * multipliers_bps[h.reserve_id] // NEUTRAL_BPS)
            if h.reserve_id in multipliers_bps
            else h
            for h in pos.holdings
        ),
        chain=None,
    )


# --------------------------------------------------------------------------
# How far the price can move
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Distance:
    status: str
    """``safe`` | ``liquidatable`` | ``no_debt`` | ``unreachable``."""
    multiplier_bps: int | None = None
    """The wallet is liquidated once the price falls below (or, for debt, rises above) this share
    of the current price, in bps."""

    @property
    def change_pct(self) -> float | None:
        """Signed percent change from today's price that triggers liquidation."""
        if self.multiplier_bps is None:
            return None
        return (self.multiplier_bps - NEUTRAL_BPS) / 100


def _first_true(pred, lo: int, hi: int) -> int | None:
    """Smallest ``x`` in ``[lo, hi]`` with ``pred(x)``, assuming ``pred`` is monotone."""
    if not pred(hi):
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if pred(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo


def fall_to_liquidation(pos: V4Position, reserve_ids: set[int] | None = None) -> Distance:
    """How far the collateral price can fall (all given reserves together) before HF < 1."""
    now = account(pos)
    if not now.has_debt:
        return Distance("no_debt")
    if now.health_factor < WAD:
        return Distance("liquidatable", NEUTRAL_BPS)
    ids = reserve_ids if reserve_ids is not None else {h.reserve_id for h in pos.collaterals}

    def safe_at(m: int) -> bool:
        return account(shocked(pos, dict.fromkeys(ids, m))).health_factor >= WAD

    m = _first_true(safe_at, 0, NEUTRAL_BPS)
    if m is None:  # cannot happen when HF >= 1 today, kept for safety
        return Distance("liquidatable", NEUTRAL_BPS)
    if m == 0:
        return Distance("unreachable", 0)  # the other collateral alone keeps HF above 1
    return Distance("safe", m)


def rise_to_liquidation(pos: V4Position, reserve_ids: set[int] | None = None) -> Distance:
    """How far the debt price can rise (all given reserves together) before HF < 1."""
    now = account(pos)
    if not now.has_debt:
        return Distance("no_debt")
    if now.health_factor < WAD:
        return Distance("liquidatable", NEUTRAL_BPS)
    ids = reserve_ids if reserve_ids is not None else {h.reserve_id for h in pos.debts}

    def unsafe_at(m: int) -> bool:
        return account(shocked(pos, dict.fromkeys(ids, m))).health_factor < WAD

    m = _first_true(unsafe_at, NEUTRAL_BPS, RISE_CAP_BPS)
    return Distance("unreachable") if m is None else Distance("safe", m)


# --------------------------------------------------------------------------
# Minimum rescue
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Rescue:
    kind: str
    """``top_up`` or ``repay``."""
    reserve_id: int
    symbol: str
    reachable: bool
    amount: int
    """In the asset's own smallest unit."""
    amount_value: int
    """The same amount as Value (1e26 per USD)."""
    hf_before: int
    hf_after: int
    note: str = ""


def _no_rescue(kind: str, h: V4Holding, hf: int, note: str, reachable: bool = False) -> Rescue:
    return Rescue(kind, h.reserve_id, h.symbol, reachable, 0, 0, hf, hf, note)


def top_up_for_target(pos: V4Position, reserve_id: int, target_hf: int = WAD) -> Rescue:
    """Least extra supply of one collateral reserve that lifts HF to ``target_hf``.

    A closed form gives the starting amount, then the real hub conversions are applied and the
    amount is nudged up until the exact account maths agrees (hub rounding makes the closed form
    a hair short).
    """
    h = pos.holding(reserve_id)
    acct = account(pos)
    if not acct.has_debt or acct.health_factor >= target_hf:
        return _no_rescue("top_up", h, acct.health_factor, "already at or above the target", True)
    if not h.is_collateral:
        return _no_rescue("top_up", h, acct.health_factor, "not enabled as collateral")
    if h.collateral_factor == 0:
        return _no_rescue("top_up", h, acct.health_factor, "collateral factor is zero")

    need_weighted = div_up(target_hf * acct.debt_value_ray, _BPS_WAD * RAY)
    extra_value = div_up(need_weighted - acct.weighted_cf_sum, h.collateral_factor)
    amount = div_up(extra_value, h.value_per_unit())

    for _ in range(60):
        shares = h.supplied_shares + h.hub.add_by_assets(amount)
        trial = replace(h, supplied_shares=shares, collateral_assets=h.hub.remove_by_shares(shares))
        hf = account(_replace_holding(pos, trial)).health_factor
        if hf >= target_hf:
            return Rescue(
                "top_up",
                h.reserve_id,
                h.symbol,
                True,
                amount,
                amount * h.value_per_unit(),
                acct.health_factor,
                hf,
            )
        amount += max(1, amount // 10_000)
    return _no_rescue("top_up", h, acct.health_factor, "could not verify an amount")


def _apply_repay(h: V4Holding, amount: int) -> V4Holding:
    """Repay premium debt first, then drawn debt; rounding goes against the borrower."""
    paid_ray = amount * RAY
    if paid_ray >= h.debt_ray():
        return replace(
            h, drawn_shares=0, premium_offset_ray=h.premium_shares * h.drawn_index
        )  # fully repaid
    from_premium = min(paid_ray, max(h.premium_debt_ray(), 0))
    drawn_restored = min(h.drawn_shares, (paid_ray - from_premium) // h.drawn_index)
    return replace(
        h,
        drawn_shares=h.drawn_shares - drawn_restored,
        premium_offset_ray=h.premium_offset_ray + from_premium,
    )


def repay_for_target(pos: V4Position, reserve_id: int, target_hf: int = WAD) -> Rescue:
    """Least repayment of one debt reserve that lifts HF to ``target_hf``."""
    h = pos.holding(reserve_id)
    acct = account(pos)
    if not acct.has_debt or acct.health_factor >= target_hf:
        return _no_rescue("repay", h, acct.health_factor, "already at or above the target", True)
    if not h.is_borrowing:
        return _no_rescue("repay", h, acct.health_factor, "not borrowed")

    max_debt_ray = acct.weighted_cf_sum * _BPS_WAD * RAY // target_hf
    amount = div_up(acct.debt_value_ray - max_debt_ray, h.value_per_unit() * RAY)
    ceiling = div_up(h.debt_ray(), RAY)

    for _ in range(60):
        a = min(amount, ceiling)
        hf = account(_replace_holding(pos, _apply_repay(h, a))).health_factor
        if hf >= target_hf:
            return Rescue(
                "repay",
                h.reserve_id,
                h.symbol,
                True,
                a,
                a * h.value_per_unit(),
                acct.health_factor,
                hf,
            )
        if a >= ceiling:
            return _no_rescue(
                "repay", h, acct.health_factor, "repaying this debt alone cannot reach the target"
            )
        amount += max(1, amount // 10_000)
    return _no_rescue("repay", h, acct.health_factor, "could not verify an amount")


# --------------------------------------------------------------------------
# What a liquidation would do
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class LiquidationResult:
    collateral_reserve_id: int
    debt_reserve_id: int
    collateral_symbol: str
    debt_symbol: str
    health_factor_before: int
    health_factor_after: int | None
    """``None`` when the debt is repaid in full."""
    bonus_bps: int
    """Liquidation bonus applied, offset by 10,000 (10,444 means 4.44%)."""
    debt_repaid: int
    collateral_removed: int
    """Collateral leaving the wallet, in the collateral asset's smallest unit (fee included)."""
    debt_value: int
    collateral_value: int
    fully_closed: bool
    bad_debt: bool = False
    """The last collateral is gone and debt remains: the spoke books the rest as a deficit."""
    unpaid_value: int = 0
    """Value (1e26 per USD) of debt left behind when ``bad_debt``; nobody pays it."""
    premium_unverified: bool = False
    """The wallet carries a risk premium or premium debt. The premium branch has never been checked
    against a real event (Gate 2 and Gate 5 saw none), and the spoke's risk-premium refresh after
    the liquidation is not modelled. See B2b in ``docs/ton-dong.md``."""

    @property
    def realised_bonus_rate(self) -> float:
        return self.collateral_value / self.debt_value - 1 if self.debt_value else 0.0


def default_pair(pos: V4Position) -> tuple[int, int] | None:
    """The biggest counting collateral and the biggest debt: the pair a liquidator would pick."""
    cols = [h for h in pos.collaterals if h.collateral_factor > 0 and h.supplied_shares > 0]
    debts = [h for h in pos.debts if h.debt_ray() > 0]
    if not cols or not debts:
        return None
    best_c = max(cols, key=lambda h: to_value(h.collateral_assets, h.decimals, h.price))
    best_d = max(debts, key=lambda h: to_value(h.debt_ray(), h.decimals, h.price))
    return best_c.reserve_id, best_d.reserve_id


class NotLiquidatable(ValueError):
    """The liquidation call would revert (or there is nothing to liquidate); the position is unchanged.

    ``reason`` is one of ``no_debt``, ``healthy``, ``no_pair``, ``same_reserve``,
    ``not_supplied``, ``not_collateral``, ``not_borrowed``, ``zero_ask``, ``must_not_leave_dust``.
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(f"{reason}: {message}")
        self.reason = reason


def _has_premium(pos: V4Position) -> bool:
    return pos.risk_premium > 0 or any(
        h.premium_shares > 0 or h.premium_offset_ray != 0 for h in pos.holdings
    )


def _write_off_debts(pos: V4Position) -> V4Position:
    """``LiquidationLogic.notifyReportDeficit``: every borrowed reserve is cleared, premium included.

    ``calculatePremiumDelta`` with ``drawnSharesTaken = drawnShares``, ``riskPremium = 0`` and the
    whole premium restored gives new premium shares 0 and new offset 0; the borrow flag goes off
    and the user's risk premium becomes 0.
    """
    return replace(
        pos,
        holdings=tuple(
            replace(h, drawn_shares=0, premium_shares=0, premium_offset_ray=0, is_borrowing=False)
            if h.is_borrowing
            else h
            for h in pos.holdings
        ),
        risk_premium=0,
    )


def liquidate_and_apply(
    pos: V4Position,
    collateral_id: int | None = None,
    debt_id: int | None = None,
    ask: int = MAX_UINT,
) -> tuple[LiquidationResult, V4Position]:
    """One ``liquidationCall`` and the wallet it leaves behind (``LiquidationLogic.liquidateUser``).

    Without a pair, :func:`default_pair` picks it. The new position has:

    * collateral: ``suppliedShares`` minus every share taken (the liquidator's and the protocol
      fee), assets re-read through the same hub preview; the collateral flag stays on even when
      the balance is zero, as in ``_liquidateCollateral``;
    * debt: drawn shares minus those liquidated, premium updated by ``calculatePremiumDelta``;
      the borrow flag goes off when no drawn shares are left (``_liquidateDebt``);
    * a deficit (``_evaluateDeficit``): all borrowed reserves are written off and the risk premium
      is 0 (``notifyReportDeficit``). The result keeps ``health_factor_after`` and
      ``unpaid_value`` from just before the write-off.

    The hub preview is reused as is: the liquidation itself moves the hub's totals a little, which
    is not modelled. ``chain`` is cleared because the new state was not read from chain.

    Raises :class:`NotLiquidatable` when the real call would revert or HF >= 1.
    """
    acct = account(pos)
    if not acct.has_debt:
        raise NotLiquidatable("no_debt", "the wallet has no debt")
    if acct.health_factor >= WAD:
        raise NotLiquidatable("healthy", f"health factor {acct.health_factor} is not below 1")
    if collateral_id is None or debt_id is None:
        pair = default_pair(pos)
        if pair is None:
            raise NotLiquidatable("no_pair", "no counting collateral or no borrowed reserve")
        collateral_id = pair[0] if collateral_id is None else collateral_id
        debt_id = pair[1] if debt_id is None else debt_id
    if collateral_id == debt_id:
        raise NotLiquidatable("same_reserve", "collateral and debt are the same reserve")
    if ask == 0:
        raise NotLiquidatable("zero_ask", "debtToCover is 0 (InvalidDebtToCover)")
    c, d = pos.holding(collateral_id), pos.holding(debt_id)
    if c.supplied_shares == 0:
        raise NotLiquidatable("not_supplied", f"{c.symbol} has no supplied shares")
    if d.drawn_shares == 0:
        raise NotLiquidatable("not_borrowed", f"{d.symbol} has no drawn shares")
    if not c.is_collateral or c.collateral_factor == 0:
        raise NotLiquidatable("not_collateral", f"{c.symbol} is not enabled as collateral")
    try:
        return _liquidate(pos, acct, c, d, ask)
    except MustNotLeaveDust as exc:
        raise NotLiquidatable("must_not_leave_dust", str(exc)) from exc


def simulate_liquidation(
    pos: V4Position, collateral_id: int, debt_id: int
) -> LiquidationResult | None:
    """The contract's own liquidation maths for an unbounded ask, or ``None`` if HF >= 1."""
    try:
        result, _ = liquidate_and_apply(pos, collateral_id, debt_id, MAX_UINT)
    except NotLiquidatable:
        return None
    return result


def _liquidate(
    pos: V4Position, acct: V4Account, c: V4Holding, d: V4Holding, ask: int
) -> tuple[LiquidationResult, V4Position]:
    cfg = V4LiquidationConfig(
        target_health_factor=pos.target_health_factor,
        health_factor_for_max_bonus=pos.health_factor_for_max_bonus,
        liquidation_bonus_factor=pos.liquidation_bonus_factor,
        max_liquidation_bonus=c.max_liquidation_bonus,
        collateral_factor=c.collateral_factor,
        liquidation_fee=c.liquidation_fee,
        label=f"{pos.spoke}/{c.symbol}",
    )
    inputs = V4LiquidationInputs(
        health_factor=acct.health_factor,
        total_debt_value_ray=acct.debt_value_ray,
        supplied_shares=c.supplied_shares,
        drawn_shares=d.drawn_shares,
        premium_debt_ray=d.premium_debt_ray(),
        drawn_index=d.drawn_index,
        collateral_decimals=c.decimals,
        debt_decimals=d.decimals,
        collateral_price=c.price,
        debt_price=d.price,
        config=cfg,
        debt_to_cover=ask,
        premium_shares=d.premium_shares,
        premium_offset_ray=d.premium_offset_ray,
        risk_premium=pos.risk_premium,
    )
    amounts = calculate_liquidation_amounts(inputs, c.hub)
    shares_delta, offset_delta, _ = premium_delta(inputs, amounts)

    new_supplied = c.supplied_shares - amounts.collateral_shares_to_liquidate
    new_c = replace(
        c,
        supplied_shares=new_supplied,
        collateral_assets=c.hub.remove_by_shares(new_supplied) if new_supplied else 0,
    )
    new_drawn = d.drawn_shares - amounts.drawn_shares_to_liquidate
    new_d = replace(
        d,
        drawn_shares=new_drawn,
        premium_shares=d.premium_shares + shares_delta,
        premium_offset_ray=d.premium_offset_ray + offset_delta,
        is_borrowing=d.is_borrowing and new_drawn > 0,  # ``_liquidateDebt`` L518-520
    )
    after_pos = replace(_replace_holding(_replace_holding(pos, new_c), new_d), chain=None)
    after = account(after_pos)

    # ``LiquidationLogic._evaluateDeficit``: collateral position empty, no other collateral left,
    # and either this debt is not fully repaid or the wallet has other borrowed reserves.
    other_borrows = borrow_count(pos) - 1
    other_collateral = active_collateral_count(pos) - 1
    bad_debt = (
        new_supplied == 0 and other_collateral == 0 and (new_d.debt_ray() > 0 or other_borrows > 0)
    )

    repaid = amount_restored(amounts, d.drawn_index)
    removed = c.hub.remove_by_shares(amounts.collateral_shares_to_liquidate)
    result = LiquidationResult(
        collateral_reserve_id=c.reserve_id,
        debt_reserve_id=d.reserve_id,
        collateral_symbol=c.symbol,
        debt_symbol=d.symbol,
        health_factor_before=acct.health_factor,
        health_factor_after=None if not after.has_debt else after.health_factor,
        bonus_bps=amounts.liquidation_bonus,
        debt_repaid=repaid,
        collateral_removed=removed,
        debt_value=to_value(repaid, d.decimals, d.price),
        collateral_value=to_value(removed, c.decimals, c.price),
        fully_closed=not after.has_debt,
        bad_debt=bad_debt,
        unpaid_value=(after.debt_value_ray // RAY) if bad_debt else 0,
        premium_unverified=_has_premium(pos),
    )
    return result, (_write_off_debts(after_pos) if bad_debt else after_pos)
