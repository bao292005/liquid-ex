"""Cạnh tranh nhiều loại liquidator (prereg-montecarlo-v3 §2, §5 unit test)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from liqex.sim import competition as cp
from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim import sizing as sz
from liqex.sim.agents import Liquidator
from tests.test_sim_path_v2 import _batch, _linear_impact

DEX1 = cp.LiqType("a", 0)


@pytest.mark.parametrize("impact", [None, 3e-9])
def test_round_single_dex_theta0_is_v2_round(impact):
    b, p = _batch(7)
    liq = Liquidator(impact=None if impact is None else _linear_impact(impact), min_profit=1.0)
    n_a = b.coll.shape[1]
    acc2 = None if impact is None else rp._WindowAccept(liq, 0, n_a, sz.Window(n_a), 100)
    acc3 = None if impact is None else rp._WindowAccept(liq, 0, n_a, sz.Window(n_a), 100)
    a2, ran2, rec2, dust2, bad2 = rp._sized_round(b, p, liq, acc2)
    a3, ran3, rec3, dust3, bad3, capx = cp.sized_round_v3(b, p, liq, acc3, [DEX1], np.zeros(b.n, int), np.array([math.inf]))
    assert ran2.sum() > 20 and not capx.any()
    for x2, x3 in ((ran2, ran3), (dust2, dust3), (bad2, bad3)):
        np.testing.assert_array_equal(x2, x3)
    np.testing.assert_array_equal(a2.debt, a3.debt)
    np.testing.assert_array_equal(a2.coll, a3.coll)
    for k, v in rec2.items():
        np.testing.assert_array_equal(rec3[k], v, err_msg=k)
    assert (rec3["prio_fee_usd"] == 0).all()
    if acc2 is not None:
        np.testing.assert_array_equal(acc2.cur, acc3.cur)


def _point(types, liq=None, seed=7, n=300, block=100, b=None, win=None, max_liq=20):
    """Một point_v3 với mọi loại đến hạn ở mọi dòng HF < 1; trả (events, batch sau, cửa sổ)."""
    if b is None:
        b, p = _batch(seed, n)
    else:
        b, p = b
    liq = liq or Liquidator()
    n_a = b.coll.shape[1]
    win = win or sz.Window(n_a)
    rows = np.flatnonzero(fv.health_factor(b, p) < 1.0)
    due = {j: rows for j, t in enumerate(types) if t.acts}
    ev = {k: [] for k in cp.EVENT_KEYS_V3}
    z = np.zeros(b.n, dtype=bool)
    _ref, cap, _ex = cp.point_v3(b, p, 0, block, due, types, liq, ev, z.copy(), z.copy(), rp.new_refused_stats(n_a),
                               win, max_liq)  # fmt: skip
    return cp._events_v3(ev), (b, p), win, cap


def test_i_identical_copy_does_not_act_after_hf_restored():
    e, *_ = _point([cp.LiqType("a", 0), cp.LiqType("b", 0)])
    first = e["k"] == 1
    assert first.sum() > 50 and (e["type"][first] == 0).all()
    done = e["pos"][first & (e["hf_after"] >= 1.0)]
    assert done.size > 0 and not np.isin(e["pos"][e["type"] == 1], done).any()
    second = e["type"] == 1
    assert second.any() and (e["hf_before"][second] < 1.0).all()


def test_ii_order_by_bid_and_later_call_sees_state():
    types = [cp.LiqType("lo", 0, theta=0.2), cp.LiqType("hi", 0, theta=0.6)]
    liq = Liquidator(impact=_linear_impact(3e-10))
    e, _, win, _ = _point(types, liq)
    assert (e["type"][e["k"] == 1] == 1).all() and (e["type"][e["k"] == 2] == 0).any()
    for pos in np.unique(e["pos"][e["k"] == 2]):
        m = e["pos"] == pos
        assert e["hf_before"][m][1] == pytest.approx(e["hf_after"][m][0], rel=1e-12)
    # V chung: lượng bán của cả hai loại vào cùng cửa sổ; chi phí biên cộng dồn = C(V cuối)
    assert win.volume(100)[1].sum() == pytest.approx(e["seized_usd"].sum(), rel=1e-12)
    pr = sz.prepare(*_batch(7, 2), 1.0)
    order = cp.auction_order(pr, [[0, 1], [1, 0]], [cp.LiqType("a", 5), cp.LiqType("b", 2)], liq, None,
                             np.array([math.inf, math.inf]))  # fmt: skip
    assert order == [[1, 0], [1, 0]]  # θ = 0: đồng hạng → d nhỏ trước


def test_iii_kho_cap_per_block_refills():
    cap = 50_000.0
    kho = [cp.LiqType("k", 0, cp.KHO, cap, 0.0, 1)]
    b, p = _batch(9, 400)
    e1, bp, _, n_cap = _point(kho, b=(b, p))
    assert e1["debt_repaid_usd"].sum() <= cap * (1 + 1e-12) and n_cap > 0
    assert e1["debt_repaid_usd"].sum() > 0.5 * cap
    e2, *_ = _point(kho, b=bp, block=101)
    assert 0 < e2["debt_repaid_usd"].sum() <= cap * (1 + 1e-12)
    assert (e1["impact_usd"] == 0).all()


@pytest.mark.parametrize("theta", [0.0, 0.4, 0.8])
def test_iv_size_rule(theta):
    liq = Liquidator(impact=_linear_impact(3e-9), min_profit=1.0)
    types = [cp.LiqType("d", 0, theta=theta), cp.LiqType("k", 0, cp.KHO, 2e5, theta, 1)]
    e, *_ = _point(types, liq)
    assert len(e["pos"]) > 10
    assert ((1 - theta) * e["profit_usd"] >= liq.min_profit - 1e-9).all()
    assert (e["x_frac"] <= 1.0).all() and (e["x_frac"] > 0).all()
    np.testing.assert_allclose(e["prio_fee_usd"], theta * e["profit_usd"], rtol=1e-12)
    assert e["debt_repaid_usd"][e["type"] == 1].sum() <= 2e5 * (1 + 1e-12)


def test_v_loser_pays_no_fee():
    types = [cp.LiqType("a", 0, theta=0.7), cp.LiqType("b", 0, theta=0.5)]
    e, *_ = _point(types)
    th = np.array([t.theta for t in types])
    np.testing.assert_allclose(e["prio_fee_usd"], th[e["type"]] * e["profit_usd"], rtol=1e-12)
    np.testing.assert_allclose(e["net_profit_usd"], e["profit_usd"] - e["prio_fee_usd"], rtol=1e-12)
    # vị thế mà bên thắng đưa HF >= 1: bên thua không có dòng nào (không phí)
    done = e["pos"][(e["k"] == 1) & (e["hf_after"] >= 1.0)]
    assert done.size and not np.isin(e["pos"][e["type"] == 1], done).any()


def test_vi_at_most_20_calls_per_position_block():
    types = [cp.LiqType(str(j), 0, c=20) for j in range(3)]
    e, *_ = _point(types, Liquidator(g=0.02))
    _, cnt = np.unique(e["pos"], return_counts=True)
    assert cnt.max() == 20


def test_vii_theta_above_one_never_acts():
    b, p, ratios = _setup_path()
    E = 1000 + 10 * np.arange(len(ratios))
    types = [cp.LiqType("x", 0, theta=1.4), cp.LiqType("y", 5)]
    run = cp.run_path_v3(b, p, E, ratios, types=types)
    assert len(run.events["pos"]) > 10 and (run.events["type"] == 1).all()
    none = cp.run_path_v3(b, p, E, ratios, types=[cp.LiqType("x", 0, theta=1.4), cp.LiqType("z", 0, cp.KHO, 1e9, 1.01)],
                          with_minimum=False)  # fmt: skip
    assert len(none.events["pos"]) == 0


def test_delay_recounts_for_every_type_after_a_call():
    """§2b: lệnh của loại nhanh (d=2) mà HF còn < 1 đặt lại trễ của loại chậm (d=5) → loại chậm không bao giờ tới
    lượt khi loại nhanh luôn ra lệnh (không impact, π = 0); bỏ loại nhanh thì loại chậm hành động."""
    b, p, ratios = _setup_path()
    E = 1000 + 10 * np.arange(len(ratios))
    liq = Liquidator(g=0.2)
    both = cp.run_path_v3(b, p, E, ratios, types=[cp.LiqType("fast", 2), cp.LiqType("slow", 5)], liquidator=liq)
    assert len(both.events["pos"]) > 20 and (both.events["type"] == 0).all()
    slow = cp.run_path_v3(b, p, E, ratios, types=[cp.LiqType("slow", 5)], liquidator=liq)
    assert len(slow.events["pos"]) > 20


def _setup_path():
    from tests.test_sim_path_v2 import _setup

    return _setup(n_t=30)


def test_load_types_rounds_d_up():
    from pathlib import Path

    ts = cp.load_types(Path(__file__).resolve().parent.parent / "data/sim_liquidators_oct2025.json")
    assert len(ts) == 8 and all(t.c == 1 for t in ts)
    assert sorted(t.d for t in ts) == [0, 1, 2, 3, 10, 10, 11, 754]
    kho = [t for t in ts if t.kho]
    assert len(kho) == 1 and kho[0].cap_usd == pytest.approx(1510578.8134084)
    assert [t.acts for t in ts].count(False) == 1  # θ = 1.407 (Làm rõ v3 (1))
    assert all(math.isinf(t.cap_usd) for t in ts if not t.kho)
