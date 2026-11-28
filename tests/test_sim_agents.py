"""Liquidator agent of ``run_path`` (prereg §3): delay k, profit threshold pi, gas G, impact hook.

Offline: positions of ``test_sim_path`` on the real Oct 2025 price path, fast engine only (the
k=0, pi=G=0 run is the one ``test_sim_path`` checks against ``stress.run_v3``).
"""

from __future__ import annotations

import numpy as np
import pytest

from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim.agents import Borrower, Liquidator, top_up
from liqex.sim.run_path import path_ratios, run_path
from tests.test_sim_fast import random_position
from tests.test_sim_path import HF_RANGE, _on_path

N_POS = 200


@pytest.fixture(scope="module")
def setup():
    path = pp.load("oct2025")
    if path.n_points < 100:
        pytest.skip("oct2025: price path missing or truncated")
    rng = np.random.default_rng(20261118)
    positions = [_on_path(random_position(rng, HF_RANGE), path) for _ in range(N_POS)]
    batch, price0 = fv.from_positions(positions)
    ratios = path_ratios(path, batch.assets)
    return batch, price0, ratios, run_path(batch, price0, ratios)


def _run(setup, **kw):
    batch, price0, ratios, _ = setup
    return run_path(batch, price0, ratios, liquidator=Liquidator(**kw))


def _same(a: dict, b: dict) -> bool:
    return all(np.array_equal(a[k], b[k]) for k in a)


def test_neutral_agent_is_the_old_walk(setup):
    base = setup[3]
    run = _run(setup, g=1.0, delay=0, min_profit=0.0, gas=0.0)
    assert len(base.events["pos"]) > 50
    assert _same(run.events, base.events) and _same(run.min_events, base.min_events)
    np.testing.assert_array_equal(run.hf, base.hf)


def _first_t(run) -> np.ndarray:
    out = np.full(N_POS, np.iinfo(int).max)
    np.minimum.at(out, run.events["pos"], run.events["t"])
    return out


def test_delay_liquidates_later(setup):
    base = setup[3]
    late = _run(setup, delay=6)
    t0, t6 = _first_t(base), _first_t(late)
    both = (t0 < np.iinfo(int).max) & (t6 < np.iinfo(int).max)
    assert both.sum() > 20
    assert (t6[both] >= t0[both] + 6).all()  # same state until the first call: exactly k later or more
    assert (late.events["hf_before"] < 1.0).all()
    # The delayed liquidator never acts at a point where HF was not < 1 when it looked.
    assert (late.hf[late.events["t"], late.events["pos"]] < 1.0).all()


def test_delay_minimum_path_too(setup):
    base, late = setup[3], _run(setup, delay=6)
    assert late.min_events["t"].min() >= base.min_events["t"].min() + 6


def test_profit_threshold_and_gas(setup):
    base = setup[3]
    rich = _run(setup, min_profit=20.0, gas=5.0)
    assert len(rich.events["pos"]) < len(base.events["pos"])
    assert (rich.events["bonus_usd"] - 5.0 >= 20.0 - 1e-9).all()
    np.testing.assert_allclose(rich.events["profit_usd"], rich.events["bonus_usd"] - 5.0)
    assert (rich.min_events["bonus_usd"] >= 25.0 - 1e-9).all()
    # Calls refused for low profit leave the position underwater: more HF < 1 at the end.
    p_end = setup[1] * setup[2][-1]
    hf_end = fv.health_factor(rich.final, p_end)
    assert (hf_end < 1).sum() >= (fv.health_factor(base.final, p_end) < 1).sum()


def _run_bor(setup, p, r=1, seed=7):
    batch, price0, ratios, _ = setup
    return run_path(batch, price0, ratios, borrower=Borrower(p=p, r=r), rng=np.random.default_rng(seed))


def test_no_rescue_is_the_old_walk(setup):
    base, run = setup[3], _run_bor(setup, p=0.0)
    assert _same(run.events, base.events) and _same(run.min_events, base.min_events)
    assert (run.topup_usd == 0).all()


def test_full_rescue_cuts_liquidations(setup):
    base, run = setup[3], _run_bor(setup, p=1.0, r=1)
    # One top-up to 1.10 does not survive the whole crash: measured 123 -> 83 calls.
    assert run.n_liquidations().sum() < 0.8 * base.n_liquidations().sum()
    assert (run.n_liquidations() > 0).sum() < (base.n_liquidations() > 0).sum()
    assert len(run.min_events["pos"]) < len(base.min_events["pos"])
    assert (run.topup_usd >= 0).all() and (run.topup_usd > 0).sum() > 20
    # Every rescued position was below 1.05 once; none of those that never got there topped up.
    never = (base.hf >= 1.05).all(axis=0)
    assert (run.topup_usd[never] == 0).all()


def test_partial_rescue_uses_the_draw(setup):
    a, b = _run_bor(setup, p=0.3, seed=1), _run_bor(setup, p=0.3, seed=1)
    assert _same(a.events, b.events)
    full = _run_bor(setup, p=1.0)
    n_base, n_a, n_full = (x.n_liquidations().sum() for x in (setup[3], a, full))
    assert n_full <= n_a <= n_base
    # One draw shared by both lanes: only drawn positions top up, on either path.
    drawn = np.random.default_rng(1).random(N_POS) < 0.3
    assert (a.topup_usd[~drawn] == 0).all() and (a.min_topup_usd[~drawn] == 0).all()
    assert (a.topup_usd[drawn] > 0).sum() > 5 and (a.min_topup_usd[drawn] > 0).sum() > 5


def test_top_up_hits_target(setup):
    batch, price0, ratios, _ = setup
    b = batch.copy()
    price = price0 * ratios[ratios.shape[0] // 2]
    hf = fv.health_factor(b, price)
    rows = np.flatnonzero(hf < 1.1)
    assert rows.size > 10
    usd = top_up(b, price, rows, 1.10)
    after = fv.health_factor(b, price)[rows]
    np.testing.assert_allclose(after, 1.10, rtol=1e-9)
    assert (usd > 0).all()


@pytest.mark.parametrize("refresh", [1, 5, 12])
def test_near_mask_changes_nothing(setup, refresh):
    batch, price0, ratios, _ = setup
    kw = {"liquidator": Liquidator(delay=2, min_profit=1.0), "borrower": Borrower(p=0.4, r=3)}
    exact = run_path(batch, price0, ratios, rng=np.random.default_rng(3), **kw)
    masked = run_path(batch, price0, ratios, rng=np.random.default_rng(3), near_hf=1.10,
                      refresh=refresh, **kw)  # fmt: skip
    assert _same(masked.events, exact.events) and _same(masked.min_events, exact.min_events)
    np.testing.assert_array_equal(masked.topup_usd, exact.topup_usd)
    assert (masked.hf <= exact.hf * (1 + 1e-12)).all()  # lower bound where far ...
    near = exact.hf < 1.10
    np.testing.assert_array_equal(masked.hf[near], exact.hf[near])  # ... exact where near
    assert (masked.hf[~near] >= 1.10).all()


def _flat(rate):
    def impact(t, tokens, usd):
        return rate * usd, 0.1 * rate * usd, np.zeros_like(usd)

    return impact


def test_impact_hook_flat_rate(setup):
    # Cost 2% of seized, whatever the volume: marginal = 2% of the call, rule bonus - 2% >= pi.
    run = _run(setup, min_profit=10.0, impact=_flat(0.02))
    e = run.events
    np.testing.assert_allclose(e["impact_usd"], 0.02 * e["seized_usd"], rtol=1e-9, atol=1e-6)
    np.testing.assert_allclose(e["profit_usd"], e["bonus_usd"] - e["impact_usd"])
    assert (e["profit_usd"] >= 10.0 - 1e-9).all() and len(e["pos"]) > 20
    np.testing.assert_allclose(run.unfilled_usd(), 0.1 * run.impact_usd(), rtol=1e-9, atol=1e-6)
    assert run.refused.sum() > 0 and run.refused.shape == (setup[2].shape[0],)
    assert (run.min_events["profit_usd"] >= 10.0 - 1e-9).all()


def test_deep_uniswap_costs_the_pool_fee(setup):
    from liqex.sim import impact_model as im

    if not (im.DATA / "sim_uni_ticks_oct2025.npz").exists():
        pytest.skip("Uniswap data for oct2025 missing")
    batch, price0, ratios, base = setup
    model = im.UniImpact("oct2025")
    run = run_path(batch, price0, ratios, liquidator=Liquidator(impact=model.for_assets(batch.assets, 1e9)))
    e = run.events
    assert len(e["pos"]) == len(base.events["pos"])  # 0.3% < bonus: same calls as without impact
    rate = e["impact_usd"] / e["seized_usd"]
    expect = {im.WETH: 0.003, im.USDC: 0.0, "0x514910771af9ca656af840dff83e8264ecf986ca": 1 - 0.997**2}
    checked = 0
    for addr, fee in expect.items():
        at = e["col"] == batch.assets.index(addr) if addr in batch.assets else np.zeros(len(rate), bool)
        if at.any():
            np.testing.assert_allclose(rate[at], fee, rtol=1e-5, atol=1e-12)
            checked += 1
    assert checked >= 2
    routed = np.isin(np.array(batch.assets)[e["col"]], [*model.routes, im.USDC])
    assert (e["skipped_usd"][routed] == 0).all()
    np.testing.assert_allclose(e["skipped_usd"][~routed], e["seized_usd"][~routed])
    assert (rate[~routed] == 0).all() and run.unfilled_usd().sum() == 0


def test_block_impact_matches_grid_one_block_later():
    """v2 §3d: trạng thái tại block g+1 (swap < g+1) = trạng thái lưới v1 tại g (swap <= g); impact trùng."""
    from liqex.sim import impact_model as im

    if not (im.DATA / "sim_uni_swaps.csv").exists() or not (im.DATA / "sim_uni_ticks_oct2025.npz").exists():
        pytest.skip("Uniswap data for oct2025 missing")
    grid_m = im.UniImpact("oct2025")
    g = grid_m.state["blocks"]
    blk = im.BlockUniImpact("oct2025", int(g[0]), int(g[-1]) + 1)
    for k in ("sqrt_price_x96", "liquidity", "tick"):
        np.testing.assert_array_equal(blk.state[k][:, g + 1 - blk.start], grid_m.state[k], err_msg=k)
    sells = {im.WETH: (500.0, 2e6), "0x514910771af9ca656af840dff83e8264ecf986ca": (5e4, 1e6)}
    for t in (0, 11, 12, 400, len(g) - 1):
        a, b = grid_m.impact(t, sells), blk.impact(int(g[t]) + 1, sells)
        assert a.cost == pytest.approx(b.cost, rel=1e-12) and a.unfilled == pytest.approx(b.unfilled, rel=1e-12)


def test_no_impact_columns_are_zero(setup):
    base = setup[3]
    assert all((base.events[k] == 0).all() for k in rp.IMPACT_KEYS)
    np.testing.assert_array_equal(base.events["profit_usd"], base.events["bonus_usd"])


def _convex(t, tokens, usd):
    return np.minimum(usd, 1e-7 * usd**2), np.zeros_like(usd), np.zeros_like(usd)


def test_impact_is_the_step_volume_and_fully_allocated(setup):
    # Convex cost per asset: the marginal costs of a step's accepted calls add up to the cost of
    # the step's accepted volume, asset by asset (telescoping).
    batch, price0, ratios, _ = setup
    run = run_path(batch, price0, ratios, with_minimum=False, liquidator=Liquidator(impact=_convex))
    e, n_a = run.events, len(batch.assets)
    total = 0.0
    for t in np.unique(e["t"]):
        at = e["t"] == t
        usd = np.bincount(e["col"][at], e["seized_usd"][at], n_a)
        cost = _convex(t, None, usd)[0]
        np.testing.assert_allclose(np.bincount(e["col"][at], e["impact_usd"][at], n_a), cost,
                                   rtol=1e-9, atol=1e-6)  # fmt: skip
        total += cost.sum()
    assert run.impact_totals()["impact_usd"] == pytest.approx(total, rel=1e-9)
    # pi = 0: every accepted call's bonus covers its marginal cost; steep cost refuses some.
    assert (e["profit_usd"] >= -1e-9).all()
    assert run.refused.sum() > 0 and 0 < len(e["pos"])


def test_zero_impact_accepts_everything(setup):
    batch, price0, ratios, base = setup

    def zero(t, tokens, usd):
        return np.zeros_like(usd), np.zeros_like(usd), np.zeros_like(usd)

    run = run_path(batch, price0, ratios, liquidator=Liquidator(impact=zero))
    assert _same(run.events, base.events) and _same(run.min_events, base.min_events)
    assert run.refused.sum() == 0 and run.min_refused.sum() == 0


def test_marginal_rule_takes_the_best_call_first(setup):
    # Two calls of the same asset, seized $100 each, bonus 8 (row 0) and 10 (row 1). Cost 0 up to
    # $100 sold, then $1 per $: the better call (row 1) goes first and is free; the second would
    # cost $100 > its bonus 8 -> refused.
    batch, price0, _, _ = setup
    b, price, rows = batch.copy(), price0, np.arange(2)

    def stub(sub, p):
        z = np.zeros(sub.n)
        rec = {"col": np.zeros(sub.n, dtype=int), "sold": np.ones(sub.n), "seized_usd": np.full(sub.n, 100.0),
               "bonus_usd": np.array([8.0, 10.0]), "debt_repaid_usd": z, "protocol_fee_usd": z,
               "bad_debt_usd": z}  # fmt: skip
        return sub.copy(), np.ones(sub.n, dtype=bool), rec

    def kink(t, tokens, usd):
        return np.maximum(usd - 100.0, 0.0), np.zeros_like(usd), np.zeros_like(usd)

    liq = Liquidator(impact=kink)
    ev = {k: [] for k in rp.EVENT_KEYS}
    blocked = np.zeros(2, dtype=bool)
    acc = rp._Accept(liq, 0, len(batch.assets))
    n_ref = rp._liquidate_point(b, price, 0, rows, stub, -1.0, 1, ev, liq, blocked, acc)
    e = rp._events(ev)
    assert n_ref == 1 and e["pos"].tolist() == [1] and blocked.tolist() == [True, False]
    assert e["impact_usd"].tolist() == [0.0] and e["profit_usd"].tolist() == [10.0]


def test_no_profit_rule_no_hanging_debt(setup):
    base = setup[3]
    assert (base.hanging_debt_usd == 0).all() and (base.min_hanging_debt_usd == 0).all()
    np.testing.assert_array_equal(base.liquidator_profit(), base.per_position("bonus_usd"))


def test_hanging_debt_is_underwater_refused_debt(setup):
    _, price0, ratios, _ = setup
    rich = _run(setup, min_profit=20.0, gas=5.0)
    p_end = price0 * ratios[-1]
    hf_end = fv.health_factor(rich.final, p_end)
    debt_end = fv.debt_usd(rich.final, p_end).sum(axis=1)
    hang = rich.hanging_debt_usd
    assert (hang > 0).sum() > 0
    # Only HF < 1 positions hang, and they hang with their whole debt.
    assert (hf_end[hang > 0] < 1).all()
    np.testing.assert_allclose(hang[hang > 0], debt_end[hang > 0])
    np.testing.assert_allclose(
        rich.liquidator_profit(), np.bincount(rich.events["pos"], rich.events["bonus_usd"] - 5.0, N_POS)
    )
    assert (rich.min_hanging_debt_usd >= 0).all()


def test_blocked_flag_set_then_cleared(setup):
    batch, price0, ratios, _ = setup
    b, price = batch.copy(), price0 * ratios[0]
    rows = np.arange(3)
    calls = []

    def stub(sub, p):  # every call "runs" and changes nothing; bonus given per call
        bonus = np.array([0.0, 5.0, 0.0]) if not calls else np.array([5.0, 5.0, 0.0])
        calls.append(1)
        z = np.zeros(sub.n)
        rec = {"debt_repaid_usd": z, "seized_usd": z, "bonus_usd": bonus, "protocol_fee_usd": z,
               "bad_debt_usd": z}  # fmt: skip
        return sub.copy(), np.ones(sub.n, dtype=bool), rec

    ev = {k: [] for k in rp.EVENT_KEYS}
    blocked = np.array([False, False, True])
    liq = Liquidator(min_profit=1.0)
    rp._liquidate_point(b, price, 0, rows, stub, -1.0, 1, ev, liq, blocked)
    assert blocked.tolist() == [True, False, True]
    rp._liquidate_point(b, price, 1, rows, stub, -1.0, 1, ev, liq, blocked)
    assert blocked.tolist() == [False, False, True]


def test_dust_attempt_moves_position_from_b1_to_dust(setup):
    # Row 0 refused for profit at t=0 (b1), then at t=1 its call would revert with
    # MustNotLeaveDust: blocked cleared, dusty set. Row 1 runs at t=1: both flags clear.
    batch, price0, ratios, _ = setup
    b, price, rows = batch.copy(), price0 * ratios[0], np.arange(2)
    calls = []

    def stub(sub, p):
        z, first = np.zeros(sub.n), not calls
        calls.append(1)
        rec = {"col": np.zeros(sub.n, dtype=int), "debt_repaid_usd": z, "seized_usd": np.full(sub.n, 50.0),
               "bonus_usd": np.array([0.0, 0.0]) if first else np.array([0.0, 5.0]),
               "protocol_fee_usd": z, "bad_debt_usd": z, "sold": z,
               "dust": np.array([False, False]) if first else np.array([True, False])}  # fmt: skip
        ran = np.array([True, True]) if first else np.array([False, True])
        return sub.copy(), ran, rec

    ev = {k: [] for k in rp.EVENT_KEYS}
    blocked, dusty = np.zeros(2, dtype=bool), np.zeros(2, dtype=bool)
    stats = rp.new_refused_stats(len(batch.assets))
    liq = Liquidator(min_profit=1.0)
    n0 = rp._liquidate_point(b, price, 0, rows, stub, -1.0, 1, ev, liq, blocked, None, dusty, stats)
    assert n0 == 2 and blocked.tolist() == [True, True] and dusty.tolist() == [False, False]
    assert stats["n"][0] == 2 and stats["seized_usd"][0] == 100.0 and stats["n"].sum() == 2
    n1 = rp._liquidate_point(b, price, 1, rows, stub, -1.0, 1, ev, liq, blocked, None, dusty, stats)
    assert n1 == 0 and blocked.tolist() == [False, False] and dusty.tolist() == [True, False]
    assert stats["n"].sum() == 2  # a dust revert is not a refusal


def test_refused_stats_carry_marginal_impact(setup):
    # Same kink as above: the refused row 0 is recorded with its marginal cost $100 at refusal.
    batch, price0, _, _ = setup
    z = np.zeros(2)

    def stub(sub, p):
        rec = {"col": np.zeros(sub.n, dtype=int), "sold": np.ones(sub.n), "seized_usd": np.full(sub.n, 100.0),
               "bonus_usd": np.array([8.0, 10.0]), "debt_repaid_usd": z, "protocol_fee_usd": z,
               "bad_debt_usd": z}  # fmt: skip
        return sub.copy(), np.ones(sub.n, dtype=bool), rec

    def kink(t, tokens, usd):
        return np.maximum(usd - 100.0, 0.0), 0.5 * np.maximum(usd - 100.0, 0.0), np.zeros_like(usd)

    liq = Liquidator(impact=kink)
    ev, blocked = {k: [] for k in rp.EVENT_KEYS}, np.zeros(2, dtype=bool)
    stats = rp.new_refused_stats(len(batch.assets))
    acc = rp._Accept(liq, 0, len(batch.assets))
    rp._liquidate_point(batch.copy(), price0, 0, np.arange(2), stub, -1.0, 1, ev, liq, blocked, acc, None, stats)
    assert stats["n"][0] == 1 and stats["impact_usd"][0] == 100.0 and stats["unfilled_usd"][0] == 50.0
    assert stats["bonus_usd"][0] == 8.0 and rp._events(ev)["impact_usd"].tolist() == [0.0]


def test_run_path_reports_dust_and_refused(setup):
    rich = _run(setup, min_profit=20.0, gas=5.0)
    assert rich.dust_debt_usd.shape == rich.hanging_debt_usd.shape
    assert not ((rich.dust_debt_usd > 0) & (rich.hanging_debt_usd > 0)).any()  # disjoint groups
    assert rich.refused_by_asset["n"].sum() == rich.refused.sum()
    assert rich.min_refused_by_asset["n"].sum() == rich.min_refused.sum()


def test_never_profitable_all_hang(setup):
    # Threshold infinite: every attempted call is refused -> no events, and the underwater-at-end
    # positions (all attempted, delay 0) hang.
    _, price0, ratios, _ = setup
    never =_run(setup, min_profit=1e12)
    assert len(never.events["pos"]) == 0
    p_end = price0 * ratios[-1]
    under = fv.health_factor(never.final, p_end) < 1
    assert under.sum() > 0
    hang = never.hanging_debt_usd > 0
    assert (hang <= under).all() and hang.sum() >= 0.9 * under.sum()
