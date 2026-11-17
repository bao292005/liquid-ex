"""Minimum liquidation, vectorised: the smallest repayment restoring HF to a target (prereg §5).

Mirror of ``liqex.engine.min_necessary.minimum_liquidation`` (close factor ignored, same
collateral/fee split, HF measured with ``burn_bad_debt=False``). The wei engine bisects on the
exact rules; here the closed form is exact up to float rounding, because without integer
rounding HF after a repayment ``v`` (USD) is ``(WT - v*b*L) / (TD - v)`` until a balance cap::

    v = (k*TD - WT) / (k - b*L)

If ``v`` exceeds what the pair can absorb (the debt balance, or the repayment that takes all of
this collateral) the target is unreachable and, as in the wei engine, the result is that cap.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from liqex.sim import fast_v3 as fv


@dataclass
class MinLiquidation:
    """Per position; zeros where HF is already at or above the target (or no pair)."""

    col: np.ndarray
    dbt: np.ndarray
    debt_to_cover: np.ndarray  # debt-asset units
    seized: np.ndarray  # collateral units, protocol fee included
    protocol_fee: np.ndarray
    debt_repaid_usd: np.ndarray
    seized_usd: np.ndarray
    reachable: np.ndarray  # bool; True also where nothing was needed
    hf_after: np.ndarray
    collateral_capped: np.ndarray  # bool: the whole collateral reserve is taken

    @property
    def bonus_usd(self) -> np.ndarray:
        return self.seized_usd - self.debt_repaid_usd


def minimum_liquidation(
    b: fv.Batch,
    price: np.ndarray,
    col: np.ndarray | None = None,
    dbt: np.ndarray | None = None,
    target: float = 1.0,
) -> MinLiquidation:
    """Smallest ``debt_to_cover`` per position; pair defaults to :func:`fast_v3.pick_pair`."""
    rows = np.arange(b.n)
    c, d, has_pair = fv.pick_pair(b, price)
    c = c if col is None else col
    d = d if dbt is None else dbt
    pc, pd = price[rows, c], price[rows, d]
    bal_c, bal_d = b.coll[rows, c], b.debt[rows, d]
    bonus, lt, fee = b.bonus[rows, c], b.lt[rows, c], b.fee[c]

    hf = fv.health_factor(b, price)
    need = has_pair & (hf < target)
    weighted = (fv.collateral_usd(b, price) * b.lt).sum(axis=1)
    total_debt = fv.debt_usd(b, price).sum(axis=1)

    with np.errstate(divide="ignore", invalid="ignore"):
        denom = target - bonus * lt
        v_usd = (target * total_debt - weighted) / denom
        # Upper bound: whole debt balance, or the repayment that seizes all of this collateral.
        hi = np.minimum(bal_d, bal_c * pc / pd / bonus)
        exact = v_usd / pd
    reachable = ~need | ((denom > 0) & (exact <= hi))
    to_cover = np.where(need, np.where(reachable, exact, hi), 0.0)

    seized, repaid, prot_fee, capped = fv.split_collateral(to_cover, pc, pd, bal_c, bonus, fee)
    # Unreachable at the collateral bound: float rounding may leave max_coll a hair below the
    # balance; the wei engine takes the whole reserve there, so do the same.
    with np.errstate(divide="ignore", invalid="ignore"):
        all_coll = bal_c * pc / pd / bonus <= bal_d
    capped = need & (capped | (~reachable & all_coll))
    seized = np.where(capped, bal_c, seized)
    prot_fee = np.where(capped, (bal_c - bal_c / bonus) * fee, prot_fee)
    seized, repaid, prot_fee = (np.where(need, x, 0.0) for x in (seized, repaid, prot_fee))
    after, _ = fv.settle(b, price, need, c, d, repaid, seized, capped, burn_bad_debt=False)
    return MinLiquidation(
        col=c,
        dbt=d,
        debt_to_cover=repaid,
        seized=seized,
        protocol_fee=prot_fee,
        debt_repaid_usd=repaid * pd,
        seized_usd=seized * pc,
        reachable=reachable,
        hf_after=fv.health_factor(after, price),
        collateral_capped=capped,
    )
