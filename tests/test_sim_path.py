"""``liqex.sim.run_path`` vs ``stress.run_v3`` on the real price paths (prereg §6b, g=1, no impact).

Offline: ``data/price_paths/{oct2025,jan2026}.json``. Positions are the random ones of
``test_sim_fast`` (assumed reserve parameters, see there) moved onto the path's real asset
addresses and t0 prices, starting HF in [1.0, 1.25] so the crash liquidates many of them.
Each scenario runs the wei engine on 150 positions (~2-5 s).
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from liqex.engine.stress import run_v3
from liqex.engine.types import PositionState
from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim.run_path import path_ratios, run_path
from tests.test_sim_fast import random_position

N_POS = 150
HF_RANGE = (1.0, 1.25)


def _on_path(p: PositionState, path: pp.PricePath) -> PositionState:
    """Same USD balances, real asset address and t0 oracle price of the path."""
    by_sym = {a.symbol: (addr, a) for addr, a in path.assets.items()}
    out = []
    for r in p.reserves:
        addr, a = by_sym[r.symbol]
        price = int(a.prices[0])
        f = r.price / price
        out.append(replace(r, asset=addr, price=price,
                           scaled_a_token_balance=int(r.scaled_a_token_balance * f),
                           scaled_variable_debt=int(r.scaled_variable_debt * f)))  # fmt: skip
    return replace(p, reserves=tuple(out))


@pytest.fixture(scope="module", params=["oct2025", "jan2026"])
def both(request):
    path = pp.load(request.param)
    if path.n_points < 100:
        pytest.skip(f"{request.param}: price path missing or truncated")
    rng = np.random.default_rng(20261117)
    positions = [_on_path(random_position(rng, HF_RANGE), path) for _ in range(N_POS)]
    wei = [run_v3(p, path) for p in positions]
    batch, price0 = fv.from_positions(positions)
    fast = run_path(batch, price0, path_ratios(path, batch.assets))
    return request.param, wei, fast


def _wei_hf(wei) -> np.ndarray:
    return np.array([[np.inf if h is None else h for _, h in w.hf_series] for w in wei]).T


def test_liquidation_counts(both):
    _, wei, fast = both
    n_wei = np.array([w.totals["n_liquidations"] for w in wei])
    assert n_wei.sum() > 50 and (n_wei > 1).sum() > 5
    mismatch = (fast.n_liquidations() != n_wei).sum()
    assert mismatch <= 0.01 * N_POS, mismatch
    assert abs(len(fast.events["pos"]) - n_wei.sum()) <= 0.01 * n_wei.sum()


@pytest.mark.parametrize("fast_key,wei_key", [("debt_repaid_usd", "debt_repaid_usd"),
                                               ("bonus_usd", "bonus_lost_usd")])  # fmt: skip
def test_totals(both, fast_key, wei_key):
    _, wei, fast = both
    w = np.array([x.totals[wei_key] for x in wei])
    f = fast.per_position(fast_key)
    assert abs(f.sum() - w.sum()) / w.sum() <= 1e-6, (f.sum(), w.sum())
    same = fast.n_liquidations() == np.array([x.totals["n_liquidations"] for x in wei])
    # Per position: 1e-6 relative plus one cent (wei engine floors USD to 1e-8 per event and
    # rounds token amounts to 1 smallest unit).
    assert (np.abs(f - w) - (1e-6 * np.abs(w) + 0.01))[same].max() <= 0


def test_hf_every_point(both):
    _, wei, fast = both
    w = _wei_hf(wei)
    assert w.shape == fast.hf.shape
    both_inf = np.isinf(w) & np.isinf(fast.hf)
    f, w = np.where(both_inf, 1.0, fast.hf), np.where(both_inf, 1.0, w)
    rel = np.abs(f - w) / w
    assert np.isfinite(rel).all()
    assert rel.max() <= 1e-6, rel.max()
