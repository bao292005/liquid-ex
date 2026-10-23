"""'How much would have saved this position?' - the minimum top-up or repayment.

Both solvers re-run the validated ``calculate_account_data`` (Gate 1, 200/200) on a modified
position and binary-search the smallest amount that lifts the health factor to ``target_hf``.
Search is exact to the wei rather than closed-form, so rounding matches the protocol.

Apply them to the position *as the liquidation tx saw it* (trace prices). That state is the
trough of the run-up, so an amount that is enough there is enough at every earlier block.

Not modelled: supply caps, borrow caps, frozen/paused reserves, isolation-mode rules and
the borrower's wallet balance. The result is the protocol-side minimum, not a promise that the
borrower could have executed it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from liqex.engine import v3_rules as v3
from liqex.engine.math import mul_div_up, v3_ray_div_floor
from liqex.engine.types import PositionState, ReserveState

HEALTH_FACTOR_LIQUIDATION_THRESHOLD = 10**18
_SEARCH_CAP = 2**120
"""Upper bound for the search; no real balance comes near it."""


@dataclass(frozen=True)
class Rescue:
    kind: str
    """``"top_up"`` (supply more collateral) or ``"repay"`` (repay debt)."""
    asset: str
    symbol: str
    reachable: bool
    amount: int
    """Smallest amount, in the asset's own units, that reaches ``target_hf``."""
    amount_base: int
    """The same amount in 8-decimal base currency."""
    hf_before: int
    hf_after: int
    note: str = ""


def _hf(position: PositionState) -> int:
    return v3.calculate_account_data(position).health_factor


def _replace_reserve(position: PositionState, asset: str, **changes) -> PositionState:
    key = asset.lower()
    return replace(
        position,
        reserves=tuple(
            replace(r, **changes) if r.asset.lower() == key else r for r in position.reserves
        ),
    )


def _smallest(ok, hi: int) -> int | None:
    """Smallest ``a`` in ``[1, hi]`` with ``ok(a)``, assuming ``ok`` is monotone; else ``None``."""
    if hi < 1 or not ok(hi):
        return None
    lo = 1
    while lo < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo


def _unreachable(kind: str, r: ReserveState, hf: int, note: str) -> Rescue:
    return Rescue(kind, r.asset, r.symbol, False, 0, 0, hf, hf, note)


def _result(kind: str, r: ReserveState, amount: int, before: int, after: int) -> Rescue:
    base = mul_div_up(amount, r.price, r.asset_unit)
    return Rescue(kind, r.asset, r.symbol, True, amount, base, before, after)


def top_up_needed(
    position: PositionState, asset: str, target_hf: int = HEALTH_FACTOR_LIQUIDATION_THRESHOLD
) -> Rescue:
    """Smallest extra supply of ``asset`` (already enabled as collateral) reaching ``target_hf``."""
    r = position.reserve(asset)
    before = _hf(position)
    if before >= target_hf:
        return Rescue("top_up", r.asset, r.symbol, True, 0, 0, before, before, "already safe")
    if not r.used_as_collateral:
        return _unreachable("top_up", r, before, "asset is not enabled as collateral")
    if v3.effective_liquidation_threshold(position, r) == 0:
        return _unreachable("top_up", r, before, "asset has a zero liquidation threshold")

    def after(amount: int) -> int:
        # Supply mints scaled = amount.rayDivFloor(index) (TokenMath).
        scaled = r.scaled_a_token_balance + v3_ray_div_floor(amount, r.normalized_income)
        return _hf(_replace_reserve(position, r.asset, scaled_a_token_balance=scaled))

    amount = _smallest(lambda a: after(a) >= target_hf, _SEARCH_CAP)
    if amount is None:
        return _unreachable("top_up", r, before, "target not reachable with this asset")
    return _result("top_up", r, amount, before, after(amount))


def repay_needed(
    position: PositionState, asset: str, target_hf: int = HEALTH_FACTOR_LIQUIDATION_THRESHOLD
) -> Rescue:
    """Smallest repayment of ``asset`` (a borrowed reserve) reaching ``target_hf``."""
    r = position.reserve(asset)
    before = _hf(position)
    if before >= target_hf:
        return Rescue("repay", r.asset, r.symbol, True, 0, 0, before, before, "already safe")
    if not r.is_borrowed:
        return _unreachable("repay", r, before, "asset is not borrowed")

    balance = v3.variable_debt_balance(r)

    def after(amount: int) -> int:
        # Repay burns scaled = amount.rayDivFloor(index); clearing the balance clears the flag.
        scaled = max(r.scaled_variable_debt - v3_ray_div_floor(amount, r.normalized_debt), 0)
        return _hf(
            _replace_reserve(
                position,
                r.asset,
                scaled_variable_debt=scaled,
                is_borrowed=scaled > 0,
            )
        )

    amount = _smallest(lambda a: after(a) >= target_hf, balance)
    if amount is None:
        return _unreachable("repay", r, before, "repaying this debt alone cannot reach the target")
    return _result("repay", r, amount, before, after(amount))
