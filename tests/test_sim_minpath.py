"""Minimum path of ``run_path`` (prereg §5) vs a wei loop: ``stress.run_v3``'s walk with every
liquidation replaced by ``min_necessary.minimum_liquidation`` of the state just before it.

Offline, real price paths ``data/price_paths/*.json``, positions as in ``test_sim_path``. To keep
the wei loop fast only the first ``T_SHORT`` points after the start are walked.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.min_necessary import minimum_liquidation
from liqex.engine.stress import _price_at, _v3_pair
from liqex.engine.types import PositionState
from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim.run_path import path_ratios, run_path
from tests.test_sim_fast import random_position
from tests.test_sim_path import HF_RANGE, _on_path

N_POS = 120
T_SHORT = 1200
DUST_USD = 0.01


def wei_minimum_run(pos: PositionState, path: pp.PricePath, n_t: int, max_liq: int = 20) -> dict:
    """Per position: n, repaid/seized/bonus USD summed over every minimum liquidation."""
    p_now = {r.asset: r.price for r in pos.reserves}
    tot = {"n": 0, "repaid": 0.0, "seized": 0.0, "bonus": 0.0}
    for i in range(n_t):
        pos = replace(pos, reserves=tuple(
            replace(r, price=_price_at(p_now[r.asset], path, r.asset, i)) for r in pos.reserves))  # fmt: skip
        for _ in range(max_liq):
            acct = v3.calculate_account_data(pos)
            pair = _v3_pair(pos)
            if not v3.is_liquidatable(acct) or pair is None:
                break
            out = minimum_liquidation(pos, *pair, account=acct).outcome
            if out.debt_to_liquidate == 0:
                break
            c, d = pos.reserve(out.collateral_asset), pos.reserve(out.debt_asset)
            repaid = out.debt_to_liquidate * d.price // d.asset_unit / 1e8
            seized = out.collateral_seized * c.price // c.asset_unit / 1e8
            if repaid < DUST_USD:
                # The wei engine keeps 1-2 units of collateral after taking "all" of it, so bad
                # debt is not burned and the loop would repay 1 unit per call forever; the
                # float path empties the reserve and burns it. Not a liquidation anyone runs.
                break
            tot["n"] += 1
            tot["repaid"] += repaid
            tot["seized"] += seized
            tot["bonus"] += seized - repaid
            pos = v3.apply_liquidation(pos, out)
    return tot


@pytest.fixture(scope="module", params=["oct2025", "jan2026"])
def runs(request):
    path = pp.load(request.param)
    if path.n_points < 100:
        pytest.skip(f"{request.param}: price path missing or truncated")
    n_t = min(T_SHORT, path.n_points)
    rng = np.random.default_rng(20261117)
    positions = [_on_path(random_position(rng, HF_RANGE), path) for _ in range(N_POS)]
    wei = [wei_minimum_run(p, path, n_t) for p in positions]
    batch, price0 = fv.from_positions(positions)
    fast = run_path(batch, price0, path_ratios(path, batch.assets)[:n_t])
    return wei, fast


def test_minimum_counts_match(runs):
    wei, fast = runs
    n_wei = np.array([w["n"] for w in wei])
    n_fast = np.bincount(fast.min_events["pos"], minlength=N_POS)
    assert n_wei.sum() > 200 and (n_wei > 1).sum() > 10
    assert fast.n_liquidations().sum() > 20  # the rule path liquidates too
    assert (n_fast != n_wei).sum() <= 0.01 * N_POS


@pytest.mark.parametrize("fast_key,wei_key", [("debt_repaid_usd", "repaid"), ("seized_usd", "seized"),
                                               ("bonus_usd", "bonus")])  # fmt: skip
def test_minimum_totals_match(runs, fast_key, wei_key):
    wei, fast = runs
    w = np.array([x[wei_key] for x in wei])
    f = fast.min_per_position(fast_key)
    assert abs(f.sum() - w.sum()) <= 1e-6 * w.sum(), (f.sum(), w.sum())
    # Per position: measured <= $0.08 (wei amounts are whole units, USD floored to 1e-8 per event).
    assert (np.abs(f - w) - (1e-6 * np.abs(w) + 0.25)).max() <= 0


def test_excess_is_mostly_positive(runs):
    """g=1 repays up to the close factor while the minimum stops at HF 1: XB >= 0 on average."""
    _, fast = runs
    xb, xc = fast.xb(), fast.xc()
    liquidated = fast.n_liquidations() > 0
    assert xb.mean() > 0 and xc.mean() > 0
    assert xb[liquidated].mean() > 0
    assert (xb < -0.01).mean() < 0.1  # negatives exist (§5 allows them) but are rare
    assert (xb[~liquidated] <= 0.01).all()  # never liquidated: XB = -minimum bonus


def test_minimum_path_lands_on_one(runs):
    _, fast = runs
    me = fast.min_events
    assert (me["hf_before"] < 1.0).all()
    # Each minimum call either restores HF = 1 or exhausts its pair (HF stays below 1).
    assert ((me["hf_after"] <= 1.0 + 1e-9) | np.isinf(me["hf_after"])).all()
    assert (np.abs(me["hf_after"] - 1.0) <= 1e-9).mean() > 0.5

