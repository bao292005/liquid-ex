"""Shock scenario generator (prereg §6): stationary block bootstrap of joint log-returns.

Source: per 25-block step log-returns of every asset at once (keeps cross-asset correlation)
from ``data/price_paths/*.json``. An asset without a usable path in a window has return 0
there (:func:`missing_share` reports how much). Returns of several windows are stacked; the
bootstrap treats the stack as circular (Politis-Romano), so a block may run across the seam.

A scenario ``s`` uses ``numpy.random.default_rng((ROOT_SEED, s))``, independent of every other
factor (common random numbers): strength ``alpha`` multiplies the same drawn returns.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from liqex.ingest.price_path import PricePath, has_path
from liqex.sim.run_path import path_ratios

ROOT_SEED = 20261117
HORIZON = 864  # points (3 days of 25-block steps), row 0 = start prices
MEAN_BLOCK = 12  # steps (1 hour)


def log_returns(path: PricePath, assets: Sequence[str]) -> np.ndarray:
    """``(T-1, A)`` log-returns per step; 0 for an asset without a usable path.

    A step touching a zero/invalid price also gets 0 (no finite return defined).
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.diff(np.log(path_ratios(path, assets)), axis=0)
    r[~np.isfinite(r)] = 0.0
    return r


def missing_share(path: PricePath, assets: Sequence[str]) -> float:
    """Share of asset columns without a usable path in ``path`` (prereg §6 'tỷ lệ')."""
    if not assets:
        return 0.0
    return float(np.mean([not has_path(path, a) for a in assets]))


def pooled_returns(paths: Sequence[PricePath], assets: Sequence[str]) -> np.ndarray:
    """Stack :func:`log_returns` of several windows (no return across two windows)."""
    return np.concatenate([log_returns(p, assets) for p in paths], axis=0)


def bootstrap_index(m: int, n: int, mean_block: float, rng: np.random.Generator) -> np.ndarray:
    """``n`` indices into a circular series of length ``m``: at each step a new block starts
    (uniform position) with probability ``1/mean_block``, else the previous index + 1."""
    new = rng.random(n) < 1.0 / mean_block
    new[0] = True
    starts = rng.integers(0, m, size=n)
    block_id = np.cumsum(new) - 1
    first = np.flatnonzero(new)
    offset = np.arange(n) - first[block_id]
    return (starts[first][block_id] + offset) % m


def scenario_ratios(
    returns: np.ndarray,
    s: int,
    *,
    alpha: float = 1.0,
    horizon: int = HORIZON,
    mean_block: float = MEAN_BLOCK,
    root: int = ROOT_SEED,
) -> np.ndarray:
    """``(horizon, A)`` price ratios ``P_t / P_0`` of scenario ``s`` (row 0 = 1), for ``run_path``."""
    rng = np.random.default_rng((root, s))
    idx = bootstrap_index(returns.shape[0], horizon - 1, mean_block, rng)
    out = np.ones((horizon, returns.shape[1]))
    out[1:] = np.exp(np.cumsum(alpha * returns[idx], axis=0))
    return out
