"""``liqex.sim.fast_min.minimum_liquidation`` vs ``min_necessary.minimum_liquidation`` (prereg §5).

Same random positions as ``test_sim_fast``; token amounts are compared in USD with the tolerance
explained in ``test_matches_wei_engine``.
"""

from __future__ import annotations

import numpy as np
import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.min_necessary import minimum_liquidation
from liqex.engine.stress import _v3_pair
from liqex.sim import fast_v3 as fv
from liqex.sim.fast_min import minimum_liquidation as fast_minimum
from tests.test_sim_fast import ADDR, ASSETS, REL, SEED, _hf_wei, random_position


@pytest.fixture(scope="module")
def cases():
    rng = np.random.default_rng(SEED + 1)
    positions = [random_position(rng, (0.6, 1.1)) for _ in range(400)]
    batch, price = fv.from_positions(positions, ADDR)
    fast = fast_minimum(batch, price)
    wei = []
    for p in positions:
        pair = _v3_pair(p)
        if pair is None or _hf_wei(p) >= 1.0:
            wei.append(None)
            continue
        m = minimum_liquidation(p, *pair)
        c, d = p.reserve(pair[0]), p.reserve(pair[1])
        out = m.outcome
        wei.append({
            "col": ADDR.index(c.asset), "dbt": ADDR.index(d.asset), "reachable": m.reachable,
            "repaid": out.debt_to_liquidate / d.asset_unit,
            "seized": out.collateral_seized / c.asset_unit,
            "fee": out.protocol_fee / c.asset_unit,
            "hf_after": m.resulting_health_factor / 1e18,
        })  # fmt: skip
    return batch, price, fast, wei


def test_nothing_needed_above_target(cases):
    _, _, fast, wei = cases
    idle =np.array([w is None for w in wei])
    assert idle.sum() > 30
    assert (fast.debt_to_cover[idle] == 0).all() and (fast.seized[idle] == 0).all()
    assert fast.reachable[idle].all()


def test_matches_wei_engine(cases):
    batch, price, fast, wei = cases
    idx = np.array([i for i, w in enumerate(wei) if w is not None])
    w = {k: np.array([wei[i][k] for i in idx]) for k in wei[idx[0]]}
    assert (fast.col[idx] == w["col"]).all() and (fast.dbt[idx] == w["dbt"]).all()
    assert (fast.reachable[idx] == w["reachable"]).all()
    assert w["reachable"].sum() > 100 and (~w["reachable"]).sum() > 20
    unit_c = 10.0 ** np.array([ASSETS[j][1] for j in w["col"]])
    unit_d = 10.0 ** np.array([ASSETS[j][1] for j in w["dbt"]])
    pc, pd = price[idx, w["col"]], price[idx, w["dbt"]]
    # The wei minimum is the first whole debt unit reaching HF >= 1, on balances rounded to one
    # unit; dHF/dv = (1 - b*L)/TD amplifies those units by 1/(1 - b*L). Tolerance in USD:
    # 1e-6 relative plus 2 smallest units of both assets, times that amplification.
    bl = batch.bonus[idx, w["col"]] * batch.lt[idx, w["col"]]
    slack_usd = 2 * (pc / unit_c + pd / unit_d) / (1 - bl)
    for key, f, p in [
        ("repaid", fast.debt_to_cover, pd),
        ("seized", fast.seized, pc),
        ("fee", fast.protocol_fee, pc),
    ]:
        excess = np.abs(f[idx] - w[key]) * p - (REL * np.abs(w[key]) * p + slack_usd)
        assert excess.max() <= 0, (key, excess.max())
    # Reachable: HF lands on the target (wei: the first unit at or above 1.0).
    reach = w["reachable"]
    assert np.abs(fast.hf_after[idx][reach] - 1.0).max() <= REL
    assert (w["hf_after"][reach] >= 1.0).all()
    # Unreachable: HF after taking the whole pair matches and stays below 1. Where all collateral
    # is gone the float HF is ~0 while the wei engine keeps 1-2 units of dust (HF up to ~1e-5).
    hf_f, hf_w = fast.hf_after[idx][~reach], w["hf_after"][~reach]
    assert (hf_w < 1.0).all()
    emptied = hf_f < 1e-12
    assert (hf_w[emptied] < 1e-4).all()
    assert (np.abs(hf_f - hf_w) <= REL * hf_w + 1e-9)[~emptied].all()
    # Totals (what XB in §5 sums): repaid and bonus USD within 1e-6 relative.
    for key in ("repaid", "seized"):
        p = pd if key == "repaid" else pc
        f = (fast.debt_to_cover if key == "repaid" else fast.seized)[idx] * p
        assert abs(f.sum() - (w[key] * p).sum()) <= REL * (w[key] * p).sum(), key
    bonus_w = (w["seized"] * pc - w["repaid"] * pd).sum()
    assert abs(fast.bonus_usd[idx].sum() - bonus_w) <= REL * bonus_w


def test_minimum_never_exceeds_rule_maximum(cases):
    """The minimum is at most what ``liquidate_once`` with g=1 repays whenever HF ends >= 1."""
    batch, price, fast, _ = cases
    after, liq = fv.liquidate_once(batch, price, 1.0)
    ok = liq.executed & fast.reachable & (fv.health_factor(after, price) >= 1.0)
    assert ok.sum() > 50
    assert (fast.debt_repaid_usd[ok] <= liq.debt_repaid_usd[ok] * (1 + REL)).all()
    assert v3.CLOSE_FACTOR_HF_THRESHOLD == 95 * 10**16  # thresholds mirrored in fast_v3
