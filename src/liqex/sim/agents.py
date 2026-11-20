"""Agent parameters of the Monte Carlo walk (prereg §3).

Liquidator: one representative agent. ``g`` greed, ``delay`` = k grid steps between seeing
HF < 1 and acting (acts only if HF is still < 1 then), and a profit rule: a call runs only if
``bonus - impact - gas >= min_profit`` (USD). ``impact`` is the step-level Uniswap slippage hook
of §4 (e.g. ``impact_model.ColumnImpact``); ``None`` means no impact. With impact the cost of a
call is its marginal step cost, calls accepted one by one (``run_path._Accept``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from liqex.sim import fast_v3 as fv

# impact(t, tokens sold per asset column (A,), USD sold per column (A,)) -> (cost, unfilled, skipped)
# USD per column, for everything sold in grid step t.
ImpactFn = Callable[[int, np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray, np.ndarray]]


@dataclass(frozen=True)
class Liquidator:
    g: float = 1.0
    delay: int = 0  # k, grid steps
    min_profit: float = 0.0  # pi, USD
    gas: float = 0.0  # G, USD per call
    impact: ImpactFn | None = None

    def profit(self, rec: dict[str, np.ndarray], cost: np.ndarray | float = 0.0) -> np.ndarray:
        """``bonus - impact - G`` per row (USD); ``cost`` = impact USD per row."""
        return rec["bonus_usd"] - cost - self.gas


@dataclass(frozen=True)
class Borrower:
    """Self-rescue: the first time HF < ``trigger``, with probability ``p`` the borrower tops up
    collateral ``r`` steps later so HF is back at ``target`` (prereg §3). The top-up is capital
    the borrower keeps, never a cost."""

    p: float = 0.0
    r: int = 1
    trigger: float = 1.05
    target: float = 1.10


def top_up(b: fv.Batch, price: np.ndarray, rows: np.ndarray, target: float) -> np.ndarray:
    """Add collateral in place so HF of ``rows`` (unique) is ``target``; returns USD added per row.

    The deposit goes to the biggest enabled collateral with a threshold; if none is left, to the
    asset with the highest threshold (enabled as collateral). Rows already at or above
    ``target``, or without debt, get nothing.
    """
    sub, p = b.take(rows), price[rows]
    idx = np.arange(sub.n)
    on = sub.coll_on & (sub.lt > 0)
    c = np.where(on.any(axis=1), np.where(on, sub.coll * p, -1.0).argmax(axis=1), sub.lt.argmax(axis=1))
    lt_c, p_c = sub.lt[idx, c], p[idx, c]
    weighted = (fv.collateral_usd(sub, p) * sub.lt).sum(axis=1)
    total_debt = fv.debt_usd(sub, p).sum(axis=1)
    ok = (fv.health_factor(sub, p) < target) & (lt_c > 0) & (p_c > 0)
    # A balance held with the flag off starts counting once enabled.
    idle_usd = np.where(sub.coll_on[idx, c], 0.0, sub.coll[idx, c] * p_c)
    with np.errstate(divide="ignore", invalid="ignore"):
        add_usd = np.where(ok, np.maximum((target * total_debt - weighted) / lt_c - idle_usd, 0.0), 0.0)
        add = np.where(ok, add_usd / p_c, 0.0)
    rr, cr = rows[ok], c[ok]
    b.coll[rr, cr] += add[ok]
    b.coll_on[rr, cr] = True
    return add_usd


def keep_rows(sub: fv.Batch, after: fv.Batch, keep: np.ndarray) -> fv.Batch:
    """``after`` with the rows not in ``keep`` reset to their balances in ``sub`` (call not run)."""
    out = after.copy()
    drop = ~keep
    out.coll[drop], out.debt[drop], out.coll_on[drop] = sub.coll[drop], sub.debt[drop], sub.coll_on[drop]
    return out
