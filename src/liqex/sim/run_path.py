"""Walk N positions along one price path with the fast V3 rules (mirror of ``stress.run_v3``).

At grid point ``t`` every asset is priced ``price0 * P_t / P_0`` (``ratios[t]``; 1 where the
path has no usable series, as ``stress._price_at``). While HF < 1 a position is liquidated with
``debt_to_cover = g x max`` at most ``max_liq_per_point`` times; a call that would not run
(no pair, nothing to repay, ``MustNotLeaveDust``) ends that position's turn at this point. Only
balances carry to the next point.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from liqex.ingest.price_path import PricePath
from liqex.sim import fast_v3 as fv

MAX_LIQ_PER_POINT = 20  # stress.MAX_LIQ_PER_POINT


def path_ratios(path: PricePath, assets: Sequence[str]) -> np.ndarray:
    """``(T, A)`` array ``P_t / P_0`` per asset column; 1.0 for an asset without a usable path."""
    out = np.ones((path.n_points, len(assets)))
    for j, addr in enumerate(assets):
        a = path.asset(addr)
        if a is None or not a.prices or int(a.prices[0]) == 0:
            continue
        p = np.array([float(int(x)) for x in a.prices[: path.n_points]])
        out[:, j] = p / p[0]
    return out


@dataclass
class PathRun:
    hf: np.ndarray  # (T, N) health factor at each point before any liquidation (inf: no debt)
    events: dict[str, np.ndarray]  # one entry per liquidation: t, k, pos, repaid/seized/bonus/fee USD...
    final: fv.Batch

    def per_position(self, key: str) -> np.ndarray:
        """Sum of event field ``key`` per position (length N)."""
        return np.bincount(self.events["pos"], weights=self.events[key], minlength=self.hf.shape[1])

    def n_liquidations(self) -> np.ndarray:
        return np.bincount(self.events["pos"], minlength=self.hf.shape[1])


EVENT_KEYS = ("t", "k", "pos", "debt_repaid_usd", "seized_usd", "bonus_usd", "protocol_fee_usd",
              "bad_debt_usd", "hf_before", "hf_after")  # fmt: skip


def run_path(
    batch: fv.Batch,
    price0: np.ndarray,
    ratios: np.ndarray,
    *,
    g: float = 1.0,
    max_liq_per_point: int = MAX_LIQ_PER_POINT,
) -> PathRun:
    """Liquidate along the path; ``price0`` is ``(N, A)`` USD at t0, ``ratios`` from :func:`path_ratios`."""
    b = batch.copy()
    n_t = ratios.shape[0]
    hf_series = np.empty((n_t, b.n))
    ev: dict[str, list[np.ndarray]] = {k: [] for k in EVENT_KEYS}
    for t in range(n_t):
        price = price0 * ratios[t]
        hf = fv.health_factor(b, price)
        hf_series[t] = hf
        rows = np.flatnonzero(hf < 1.0)
        for k in range(1, max_liq_per_point + 1):
            if rows.size == 0:
                break
            sub, p_sub = b.take(rows), price[rows]
            after, liq = fv.liquidate_once(sub, p_sub, g)
            ran = liq.executed
            if not ran.any():
                break
            hf_after = fv.health_factor(after, p_sub)
            m, cnt = ran, int(ran.sum())
            for key, val in (
                ("t", np.full(cnt, t)), ("k", np.full(cnt, k)), ("pos", rows[m]),
                ("debt_repaid_usd", liq.debt_repaid_usd[m]), ("seized_usd", liq.seized_usd[m]),
                ("bonus_usd", liq.bonus_usd[m]), ("protocol_fee_usd", liq.protocol_fee[m] * p_sub[m, liq.col[m]]),
                ("bad_debt_usd", liq.bad_debt_usd[m]), ("hf_before", fv.health_factor(sub, p_sub)[m]),
                ("hf_after", hf_after[m]),
            ):  # fmt: skip
                ev[key].append(val)
            b.put(rows, after)
            rows = rows[ran & (hf_after < 1.0)]
    events = {
        k: (np.concatenate(v) if v else np.zeros(0)).astype(int if k in ("t", "k", "pos") else float)
        for k, v in ev.items()
    }
    return PathRun(hf=hf_series, events=events, final=b)
