"""Engine v2 (prereg-montecarlo-v2): vòng lệnh tự thu nhỏ, cửa sổ phục hồi, thời gian theo sự kiện."""

from __future__ import annotations

import numpy as np
import pytest

from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim import sizing as sz
from liqex.sim.agents import Liquidator
from tests.test_sim_fast import random_position


def _batch(seed: int, n: int = 300, hf=(0.6, 1.1)):
    rng = np.random.default_rng(seed)
    return fv.from_positions([random_position(rng, hf) for _ in range(n)])


@pytest.mark.parametrize("seed", [1, 2])
def test_round_without_impact_is_liquidate_once(seed):
    b, p = _batch(seed)
    after_v1, liq = fv.liquidate_once(b, p)
    after, ran, rec, dust, bad = rp._sized_round(b, p, Liquidator(), None, sizing=True, dust_shrink=False)
    assert ran.sum() > 50 and not bad.any()
    np.testing.assert_array_equal(ran, liq.executed)
    np.testing.assert_array_equal(dust, liq.dust)
    np.testing.assert_allclose(after.coll, after_v1.coll, rtol=1e-12, atol=0)
    np.testing.assert_allclose(after.debt, after_v1.debt, rtol=1e-12, atol=0)
    np.testing.assert_allclose(rec["bonus_usd"][ran], liq.bonus_usd[ran], rtol=1e-9)
    np.testing.assert_array_equal(rec["x_frac"][ran], 1.0)


def test_dust_shrink_runs_the_dust_calls():
    b, p = _batch(5, 600)
    _, liq = fv.liquidate_once(b, p)
    assert liq.dust.any()
    after, ran, rec, dust, _ = rp._sized_round(b, p, Liquidator(), None, dust_shrink=True)
    shrunk = liq.dust & ran
    assert shrunk.any() and (rec["x_frac"][shrunk] < 1).all()
    left_d = (b.debt - after.debt)[shrunk]
    assert (left_d >= 0).all()
    assert not (dust & ran).any()


def _linear_impact(rate_per_usd: float):
    """C(V) = rate · V² (lồi), tính trên tổng USD mọi tài sản."""

    def f(t, tokens, usd):
        tot = usd.sum()
        cost = np.where(usd > 0, rate_per_usd * tot * usd, 0.0)
        z = np.zeros_like(usd)
        return cost, z, z

    return f


def test_impact_shrinks_calls_and_profit_holds():
    b, p = _batch(7)
    liq = Liquidator(impact=_linear_impact(3e-9), min_profit=1.0)
    win = sz.Window(b.coll.shape[1])
    acc = rp._WindowAccept(liq, 0, b.coll.shape[1], win, 100)
    _after, ran, rec, _dust, _bad = rp._sized_round(b, p, liq, acc)
    assert ran.any() and (rec["x_frac"][ran] < 1).any()
    assert (rec["profit_usd"][ran] >= liq.min_profit - 1e-9).all()
    # chi phí biên cộng dồn (telescope) = C(V cuối)
    assert rec["impact_usd"][ran].sum() == pytest.approx(acc.cur[0], rel=1e-9)
    acc.commit()
    _tok, usd = win.volume(110)
    assert usd.sum() == pytest.approx(rec["seized_usd"][ran].sum(), rel=1e-12)
    assert win.volume(125)[1].sum() == 0.0  # 125 − 25 = 100: đã ra khỏi cửa sổ


def test_window_raises_cost_of_next_block():
    b, p = _batch(7)
    liq = Liquidator(impact=_linear_impact(1e-7))
    win = sz.Window(b.coll.shape[1])
    win.add(90, np.ones(b.coll.shape[1]), np.full(b.coll.shape[1], 1e5))
    acc = rp._WindowAccept(liq, 0, b.coll.shape[1], win, 100)
    assert acc.cur[0] > 0
    _, ran_w, rec_w, *_ = rp._sized_round(b, p, liq, acc)
    acc0 = rp._WindowAccept(liq, 0, b.coll.shape[1], sz.Window(b.coll.shape[1]), 100)
    _, ran_0, rec_0, *_ = rp._sized_round(b, p, liq, acc0)
    assert rec_w["seized_usd"][ran_w].sum() < rec_0["seized_usd"][ran_0].sum()


def _crash(seed: int, n_t: int, n_a: int, vol: float = 0.02, drift: float = -0.004) -> np.ndarray:
    """(T, A) tỷ lệ giá: bước ngẫu nhiên đi xuống; cột 0 giữ 1 (stablecoin)."""
    rng = np.random.default_rng(seed)
    lr = rng.normal(drift, vol, size=(n_t, n_a))
    lr[0] = 0.0
    out = np.exp(np.cumsum(lr, axis=0))
    out[:, 0] = 1.0
    return out


def _setup(seed=11, n=200, n_t=40):
    rng = np.random.default_rng(seed)
    b, p = fv.from_positions([random_position(rng, (1.0, 1.25)) for _ in range(n)])
    return b, p, _crash(seed, n_t, b.coll.shape[1])


@pytest.mark.parametrize("borrower", [None, rp.Borrower(p=0.5, r=3)])
def test_v2_on_every_block_equals_v1(borrower):
    """E = mọi block, k = 0, không impact, không tự thu nhỏ/bụi → trùng run_path v1."""
    b, p, ratios = _setup()
    kw = {"borrower": borrower, "rng": np.random.default_rng(1) if borrower else None}
    v1 = rp.run_path(b, p, ratios, **kw)
    kw["rng"] = np.random.default_rng(1) if borrower else None
    v2 = rp.run_path_v2(b, p, np.arange(100, 100 + len(ratios)), ratios, sizing=False, dust_shrink=False, **kw)
    assert len(v1.events["pos"]) > 30
    np.testing.assert_array_equal(v2.blocks, np.arange(100, 100 + len(ratios)))
    np.testing.assert_allclose(v2.hf, v1.hf, rtol=1e-12)
    for ev1, ev2 in ((v1.events, v2.events), (v1.min_events, v2.min_events)):
        for key in rp.EVENT_KEYS:
            np.testing.assert_allclose(ev2[key], ev1[key], rtol=1e-12, err_msg=key)
    np.testing.assert_allclose(v2.topup_usd, v1.topup_usd, rtol=1e-12)
    np.testing.assert_array_equal(v2.refused, v1.refused)


def test_sparse_events_delay_in_blocks():
    b, p, ratios = _setup(n_t=30)
    E = 1000 + 10 * np.arange(len(ratios))
    run = rp.run_path_v2(b, p, E, ratios, liquidator=Liquidator(delay=3))
    blk = run.blocks
    assert set(E) <= set(blk) and set(E[:-1] + 3) <= set(blk) and (np.diff(blk) > 0).all()
    t_blk = blk[run.events["t"]]
    assert len(t_blk) > 20
    # thanh lý chỉ ở e + k hoặc lần đếm lại e + 2k, e + 3k (k = 3 < khoảng cách sự kiện 10)
    assert set((t_blk - E[0]) % 10) <= {3, 6, 9} and 3 in set((t_blk - E[0]) % 10)
    # giá tại e + jk = giá sự kiện e: vị thế không bị thanh lý ở thời điểm trước giữ nguyên HF
    for ti in np.flatnonzero(~run.is_event):
        assert blk[ti] == blk[ti - 1] + 3
        hit = run.events["pos"][run.events["t"] == ti - 1]
        keep = np.setdiff1d(np.arange(b.n), hit)
        np.testing.assert_array_equal(run.hf[ti, keep], run.hf[ti - 1, keep])
    first = rp.run_path_v2(b, p, E, ratios, with_minimum=False)
    assert (first.blocks == E).all() and (first.events["t"] >= 0).all()


def test_recount_delay_and_rescue_in_blocks():
    """k đếm lại sau thanh lý; tự cứu ở block + r dù không có sự kiện."""
    b, p, ratios = _setup(n_t=30)
    E = 1000 + 40 * np.arange(len(ratios))
    run = rp.run_path_v2(b, p, E, ratios, liquidator=Liquidator(g=0.2, delay=7), with_minimum=False)
    offs = (run.blocks - E[0]) % 40
    blk = set(run.blocks.tolist())
    assert all(x - 7 in blk for x in run.blocks[~run.is_event])  # mọi thời điểm ngoài E = thời điểm trước + k
    assert (offs == 14).any()  # lần xét thứ hai: e + 2k
    bor = rp.Borrower(p=1.0, r=25, trigger=1.05, target=1.10)
    res = rp.run_path_v2(b, p, E, ratios, borrower=bor, rng=np.random.default_rng(0), with_minimum=False)
    assert res.topup_usd.sum() > 0 and ((res.blocks - E[0]) % 40 == 25).any()


def test_impact_hook_gets_blocks():
    b, p, ratios = _setup(n_t=20)
    E = 500 + 10 * np.arange(len(ratios))
    seen = []
    base = _linear_impact(3e-9)

    def f(t, tok, usd):
        seen.append(t)
        return base(t, tok, usd)

    run = rp.run_path_v2(b, p, E, ratios, liquidator=Liquidator(impact=f), with_minimum=False)
    assert seen and set(seen) <= set(run.blocks.tolist())
    assert (run.events["x_frac"] <= 1).all() and len(run.events["x_frac"]) == len(run.events["pos"])
