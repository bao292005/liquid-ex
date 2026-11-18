import numpy as np
import pytest

from liqex.sim.uni_impact import Q96, impact_sell, sell0, sell1, to_raw

SP2 = 2.0 * Q96  # sqrtP = 2 -> P = 4 raw token1 per raw token0


@pytest.mark.parametrize("fee", [100, 500, 3000, 10000])
def test_tiny_sale_impact_equals_fee(fee):
    for is0 in (True, False):
        imp = impact_sell(is0, 1e-3, SP2, 1e18, fee)
        assert imp == pytest.approx(fee / 1e6, rel=1e-6)


def test_impact_monotonic_in_amount():
    amounts = np.logspace(0, 8, 40)
    for is0 in (True, False):
        imp = impact_sell(is0, amounts, SP2, 1e6, 3000)
        assert np.all(np.diff(imp) > 0)
        assert imp[0] > 0.003 - 1e-9 and imp[-1] < 1


def test_hand_example_token0():
    # L=1000, sqrtP=2, f=0.3%, dx=100: dx'=99.7, sqrtP'=2000/1199.4, dy=1000(2-sqrtP')
    dy, sp_new, imp = sell0(100.0, SP2, 1000.0, 3000)
    assert sp_new / Q96 == pytest.approx(2000 / 1199.4, rel=1e-12)
    assert dy == pytest.approx(1000 * (2 - 2000 / 1199.4), rel=1e-12)
    assert imp == pytest.approx(1 - 0.997 * 1000 / 1199.4, rel=1e-12)  # 0.16875104...
    assert imp == pytest.approx(0.168751042, abs=1e-9)


def test_hand_example_token1():
    # L=1000, sqrtP=2, f=0, dy=400: sqrtP'=2.4, dx=1000(1/2-1/2.4)=83.33, impact=1-83.33*4/400=1/6
    dx, sp_new, imp = sell1(400.0, SP2, 1000.0, 0)
    assert sp_new / Q96 == pytest.approx(2.4)
    assert dx == pytest.approx(250 / 3)
    assert imp == pytest.approx(1 / 6)


def test_token1_mirrors_token0():
    # selling token1 in pool sqrtP equals selling token0 in the mirrored pool 1/sqrtP
    amt = np.array([1.0, 50.0, 3000.0])
    a = impact_sell(False, amt, SP2, 777.0, 500)
    b = impact_sell(True, amt, Q96 / 2.0, 777.0, 500)
    assert np.allclose(a, b, rtol=1e-12)


def test_decimals_only_scale_amount():
    # same human amount: raw amount scales with 10^decimals, impact is invariant if L scales alike
    assert to_raw(1.5, 6) == pytest.approx(1.5e6)
    i6 = impact_sell(True, to_raw(10, 6), SP2, 1e9, 500)
    i18 = impact_sell(True, to_raw(10, 18), SP2, 1e21, 500)
    assert i6 == pytest.approx(i18, rel=1e-12)
