"""Cỡ lệnh tự thu nhỏ (prereg v2 §2, unit test bắt buộc §6)."""

from __future__ import annotations

import numpy as np
import pytest

from liqex.sim import fast_v3 as fv
from liqex.sim import sizing as sz
from tests.test_sim_fast import random_position


def _concave(a: float, b: float, c: float):
    """π(x) = a·x − b·x² − c (lõm), dạng bonus tuyến tính − impact lồi − G."""
    return lambda x: a * x - b * x * x - c


@pytest.mark.parametrize("seed", range(40))
def test_size_bounds_and_maximality(seed):
    rng = np.random.default_rng(seed)
    x_max = float(np.exp(rng.uniform(0, 15)))
    a = rng.uniform(0.01, 0.1)
    b = a / (x_max * rng.uniform(0.05, 3.0))
    c = rng.uniform(0, 0.2) * a * a / (4 * b)
    pi = rng.uniform(0, 0.3) * a * a / (4 * b)
    prof = _concave(a, b, c)
    ok = lambda x: prof(x) >= pi
    x = sz.find_size(ok, x_max)
    if x is None:  # mọi điểm thử đều không đạt
        assert not any(ok(x_max * j / 16) for j in range(1, 17))
        return
    assert 0 < x <= x_max and prof(x) >= pi
    if x < x_max:
        assert prof(min(x_max, x + x_max * 2.0**-28)) < pi


def test_full_size_when_profitable_everywhere():
    assert sz.find_size(lambda x: True, 123.0) == 123.0


def test_no_impact_takes_x_max():
    """Không impact, G+π = 0: π(x) = bonus(x) >= 0 → x* = X."""
    bonus_rate = 0.05
    assert sz.find_size(lambda x: bonus_rate * x >= 0.0 - sz.PROFIT_TOL, 7.5e6) == 7.5e6


def test_refuse_when_nothing_profitable():
    calls = []

    def ok(x):
        calls.append(x)
        return False

    assert sz.find_size(ok, 16.0) is None
    assert calls == [16.0] + [float(j) for j in range(15, 0, -1)]  # X rồi lưới thô j = 15…1, không chia đôi


def test_bisection_uses_24_rounds():
    calls = []

    def ok(x):
        calls.append(x)
        return x <= 5.3

    x = sz.find_size(ok, 16.0)
    assert len(calls) == 1 + 11 + 24  # X, j = 15…5 (j=5 đạt), 24 vòng
    assert 5.3 - 2.0**-24 <= x <= 5.3


def _batch(seed: int, n: int = 300):
    rng = np.random.default_rng(seed)
    return fv.from_positions([random_position(rng, (0.6, 1.1)) for _ in range(n)])


@pytest.mark.parametrize("g", [1.0, 0.5])
def test_prepare_matches_liquidate_once(g):
    b, price = _batch(3)
    pr = sz.prepare(b, price, g)
    _, liq = fv.liquidate_once(b, price, g)
    for i in np.flatnonzero(liq.executed):
        s, r, f, _ = sz.amounts(pr, i, pr.x_max[i])
        assert (s, r, f) == pytest.approx((liq.seized[i], liq.debt_repaid[i], liq.protocol_fee[i]), rel=1e-12)
        assert pr.col[i] == liq.col[i] and pr.dbt[i] == liq.dbt[i]
    for i in np.flatnonzero(liq.dust):
        assert sz.leaves_dust(pr, i, pr.x_max[i])
    assert not (pr.x_max[pr.hf >= 1.0] > 0).any()


def test_dust_cap_leaves_exactly_the_threshold():
    b, price = _batch(5, 600)
    pr = sz.prepare(b, price)
    rows = [i for i in range(b.n) if pr.x_max[i] > 0 and sz.leaves_dust(pr, i, pr.x_max[i])]
    assert rows, "fixture cần ít nhất một lệnh X để lại bụi"
    for i in rows:
        x = sz.dust_cap(pr, i, pr.x_max[i])
        if x <= 0:
            continue
        s, r, _, _ = sz.amounts(pr, i, x)
        left = min((pr.bal_d[i] - r) * pr.pd[i], (pr.bal_c[i] - s) * pr.pc[i])
        assert left == pytest.approx(fv.MIN_LEFTOVER_BASE, rel=1e-9)
        assert not sz.leaves_dust(pr, i, x * (1 - 1e-9))
