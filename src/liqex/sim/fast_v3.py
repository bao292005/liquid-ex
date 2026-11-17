"""Fast Aave V3 liquidation rules: numpy float64, vectorised over N positions (prereg §6b).

Mirrors ``liqex.engine.v3_rules`` (the wei-exact engine, which stays the reference) without
integer rounding. A batch of N positions over a fixed list of A assets is held as ``(N, A)``
arrays in token units and USD. eMode is resolved once, when the batch is built: ``lt`` and
``bonus`` already hold each position's effective threshold and bonus per asset.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from liqex.engine import v3_rules as v3
from liqex.engine.types import PositionState

CLOSE_FACTOR = 0.5  # DEFAULT_LIQUIDATION_CLOSE_FACTOR
CLOSE_FACTOR_HF_THRESHOLD = 0.95
MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD = 2_000.0  # USD
MIN_LEFTOVER_BASE = 1_000.0  # USD


@dataclass
class Batch:
    """N positions x A assets. Amounts are underlying token units (index already applied)."""

    assets: tuple[str, ...]
    coll: np.ndarray  # (N, A) aToken balance
    debt: np.ndarray  # (N, A) variable debt balance
    coll_on: np.ndarray  # (N, A) bool, used as collateral
    lt: np.ndarray  # (N, A) effective liquidation threshold, fraction (0.825)
    bonus: np.ndarray  # (N, A) effective liquidation bonus, factor (1.05)
    fee: np.ndarray  # (A,) liquidation protocol fee, share of the bonus (0.1)

    @property
    def n(self) -> int:
        return self.coll.shape[0]

    def copy(self) -> Batch:
        return Batch(
            self.assets,
            self.coll.copy(),
            self.debt.copy(),
            self.coll_on.copy(),
            self.lt,
            self.bonus,
            self.fee,
        )

    def take(self, rows: np.ndarray) -> Batch:
        """Sub-batch of ``rows`` (copies)."""
        return Batch(self.assets, self.coll[rows], self.debt[rows], self.coll_on[rows],
                     self.lt[rows], self.bonus[rows], self.fee)  # fmt: skip

    def put(self, rows: np.ndarray, sub: Batch) -> None:
        """Write the balances of ``sub`` (from :meth:`take`) back into ``rows``, in place."""
        self.coll[rows], self.debt[rows], self.coll_on[rows] = sub.coll, sub.debt, sub.coll_on


def from_positions(
    positions: Sequence[PositionState], assets: Sequence[str] | None = None
) -> tuple[Batch, np.ndarray]:
    """Build a :class:`Batch` and the ``(N, A)`` USD price matrix from wei-exact positions.

    Column order follows ``assets`` (default: first appearance). Keep it equal to each
    position's reserve order if you need ties in the pair choice to break the same way.
    """
    if assets is None:
        seen: dict[str, None] = {}
        for p in positions:
            for r in p.reserves:
                seen.setdefault(r.asset.lower(), None)
        assets = tuple(seen)
    assets = tuple(a.lower() for a in assets)
    col = {a: j for j, a in enumerate(assets)}
    n, a = len(positions), len(assets)
    coll, debt = np.zeros((n, a)), np.zeros((n, a))
    on = np.zeros((n, a), dtype=bool)
    lt, bonus = np.zeros((n, a)), np.ones((n, a))
    fee, price = np.zeros(a), np.zeros((n, a))
    for i, p in enumerate(positions):
        for r in p.reserves:
            j = col[r.asset.lower()]
            unit = r.asset_unit
            coll[i, j] = v3.a_token_balance(r) / unit
            if r.is_borrowed:
                debt[i, j] = v3.variable_debt_balance(r) / unit
            on[i, j] = r.used_as_collateral
            lt[i, j] = v3.effective_liquidation_threshold(p, r) / 1e4
            bonus[i, j] = v3.effective_liquidation_bonus(p, r) / 1e4
            fee[j] = r.liquidation_protocol_fee / 1e4
            price[i, j] = r.price / 1e8
    return Batch(assets, coll, debt, on, lt, bonus, fee), price


def collateral_usd(b: Batch, price: np.ndarray) -> np.ndarray:
    """(N, A) value of each collateral counted by the pool (flag on)."""
    return np.where(b.coll_on, b.coll * price, 0.0)


def debt_usd(b: Batch, price: np.ndarray) -> np.ndarray:
    return b.debt * price


def health_factor(b: Batch, price: np.ndarray) -> np.ndarray:
    """(N,) health factor; ``inf`` where there is no debt (wei engine: ``uint256.max``)."""
    weighted = (collateral_usd(b, price) * b.lt).sum(axis=1)
    total_debt = debt_usd(b, price).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(total_debt > 0, weighted / total_debt, np.inf)


def health_factor_rows(b: Batch, price: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """:func:`health_factor` of ``rows`` only, without building a sub-batch."""
    p = price[rows]
    weighted = (np.where(b.coll_on[rows], b.coll[rows] * p, 0.0) * b.lt[rows]).sum(axis=1)
    total_debt = (b.debt[rows] * p).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(total_debt > 0, weighted / total_debt, np.inf)


def pick_pair(b: Batch, price: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``stress._v3_pair``: biggest collateral (flag on, balance > 0, threshold > 0) and biggest
    debt by USD value. Returns ``(col_idx, debt_idx, has_pair)``; ties go to the lower column."""
    cv = np.where(b.coll_on & (b.coll > 0) & (b.lt > 0), b.coll * price, -1.0)
    dv = np.where(b.debt > 0, b.debt * price, -1.0)
    c, d = cv.argmax(axis=1), dv.argmax(axis=1)
    rows = np.arange(b.n)
    return c, d, (cv[rows, c] >= 0) & (dv[rows, d] >= 0)


@dataclass
class Liquidation:
    """Per-position result of one :func:`liquidate_once` call; zeros where nothing ran."""

    executed: np.ndarray  # bool
    col: np.ndarray  # collateral column
    dbt: np.ndarray  # debt column
    debt_repaid: np.ndarray  # debt-asset units
    seized: np.ndarray  # collateral units, protocol fee included
    protocol_fee: np.ndarray  # collateral units
    debt_repaid_usd: np.ndarray
    seized_usd: np.ndarray
    close_factor_capped: np.ndarray  # bool
    dust: np.ndarray  # bool: the call would revert with MustNotLeaveDust (not executed)
    bad_debt_usd: np.ndarray  # debt burned as deficit because no collateral is left

    @property
    def bonus_usd(self) -> np.ndarray:
        return self.seized_usd - self.debt_repaid_usd


def split_collateral(to_cover, pc, pd, bal_c, bonus, fee):
    """``available_collateral_to_liquidate`` (v3_rules :184), element-wise.

    Returns ``(seized incl. fee, debt repaid, protocol fee, collateral_capped)``.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        max_coll = to_cover * pd / pc * bonus
        coll_capped = max_coll > bal_c
        seized = np.where(coll_capped, bal_c, max_coll)
        repaid = np.where(coll_capped, bal_c * pc / pd / bonus, to_cover)
        prot_fee = (seized - seized / bonus) * fee
    return seized, repaid, prot_fee, coll_capped


def settle(b, price, mask, c, d, repaid, seized, coll_capped, *, burn_bad_debt=True):
    """``apply_liquidation`` (v3_rules :340) for rows in ``mask``; returns ``(new batch, bad debt USD)``.

    Bad debt (``leaves_no_collateral``): the whole collateral reserve was taken and no other
    collateral value is left; every remaining debt is then burned.
    """
    rows = np.arange(b.n)
    coll_c_usd = np.where(b.coll_on[rows, c], b.coll[rows, c] * price[rows, c], 0.0)
    other_coll = collateral_usd(b, price).sum(axis=1) - coll_c_usd
    wipe = mask & coll_capped & b.coll_on[rows, c] & (other_coll < 1e-8)

    new = b.copy()
    rr, cr, dr = rows[mask], c[mask], d[mask]
    new.coll[rr, cr] = np.where(coll_capped[mask], 0.0, np.maximum(b.coll[rr, cr] - seized[mask], 0.0))
    new.debt[rr, dr] = np.maximum(b.debt[rr, dr] - repaid[mask], 0.0)
    bad_debt = np.where(wipe, debt_usd(new, price).sum(axis=1), 0.0)
    if burn_bad_debt:
        new.debt[wipe] = 0.0
    else:
        bad_debt[:] = 0.0
    new.coll_on &= new.coll > 0
    return new, bad_debt


def liquidate_once(b: Batch, price: np.ndarray, g: float | np.ndarray = 1.0) -> tuple[Batch, Liquidation]:
    """One ``liquidationCall`` per position with HF < 1, ``debt_to_cover = g x max`` (prereg §3).

    Follows ``v3_rules.simulate_liquidation`` + ``apply_liquidation`` (bad debt burned). Calls
    that would revert (``MustNotLeaveDust``) or repay nothing are not executed, as in
    ``stress.run_v3``. Returns the new batch (inputs untouched) and the per-position result.
    """
    rows = np.arange(b.n)
    hf = health_factor(b, price)
    c, d, has_pair = pick_pair(b, price)
    pc, pd = price[rows, c], price[rows, d]
    bal_c, bal_d = b.coll[rows, c], b.debt[rows, d]
    coll_on_c = b.coll_on[rows, c]
    coll_c_usd = np.where(coll_on_c, bal_c * pc, 0.0)  # GenericLogic value of this reserve
    debt_d_usd = bal_d * pd
    total_debt = debt_usd(b, price).sum(axis=1)
    bonus, fee = b.bonus[rows, c], b.fee[c]

    # max_liquidatable_debt (v3_rules :142)
    cf_zone = (
        (coll_c_usd >= MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD)
        & (debt_d_usd >= MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD)
        & (hf > CLOSE_FACTOR_HF_THRESHOLD)
    )
    default_usd = CLOSE_FACTOR * total_debt
    capped = cf_zone & (debt_d_usd > default_usd)
    with np.errstate(divide="ignore", invalid="ignore"):
        max_debt = np.where(capped, default_usd / pd, bal_d)
        to_cover = np.minimum(g * max_debt, max_debt)
        seized, repaid, prot_fee, coll_capped = split_collateral(to_cover, pc, pd, bal_c, bonus, fee)

    # leaves_forbidden_dust (v3_rules :226)
    partial = (repaid < bal_d) & (seized < bal_c)
    dust = partial & (
        ((bal_d - repaid) * pd < MIN_LEFTOVER_BASE) | ((bal_c - seized) * pc < MIN_LEFTOVER_BASE)
    )
    run = (hf < 1.0) & has_pair & (repaid > 0) & ~dust
    dust &= (hf < 1.0) & has_pair

    new, bad_debt = settle(b, price, run, c, d, repaid, seized, coll_capped)
    z = np.zeros(b.n)
    return new, Liquidation(
        executed=run,
        col=c,
        dbt=d,
        debt_repaid=np.where(run, repaid, z),
        seized=np.where(run, seized, z),
        protocol_fee=np.where(run, prot_fee, z),
        debt_repaid_usd=np.where(run, repaid * pd, z),
        seized_usd=np.where(run, seized * pc, z),
        close_factor_capped=run & capped,
        dust=dust,
        bad_debt_usd=bad_debt,
    )
