import numpy as np
import pytest

from liqex.sim.uni_state import InitState, price0_in_1, state_series, swaps_from_rows


def _word(v: int) -> str:
    return (v % (1 << 256)).to_bytes(32, "big").hex()


def _data(sp: int, liq: int, tick: int) -> str:
    return "0x" + _word(-5) + _word(7) + _word(sp) + _word(liq) + _word(tick)


INIT = InitState(sqrt_price_x96=1000, liquidity=50, tick=-1)


def test_swaps_sorted_and_decoded():
    s = swaps_from_rows([110, 105, 110], [3, 9, 1], [_data(3, 30, 3), _data(1, 10, 1), _data(2, 20, -2)])
    assert s.blocks.tolist() == [105, 110, 110]
    assert s.sqrt_price_x96.tolist() == [1.0, 2.0, 3.0]  # (110,1) before (110,3)
    assert s.tick.tolist() == [1, -2, 3]


def test_state_series_last_swap_hold_and_age():
    s = swaps_from_rows([105, 110, 110, 140], [9, 1, 3, 0],
                        [_data(1, 10, 1), _data(2, 20, 2), _data(3, 30, 3), _data(4, 40, 4)])  # fmt: skip
    grid = np.array([100, 105, 125, 150])
    st = state_series(s, INIT, grid, start=100)
    assert st["sqrt_price_x96"].tolist() == [1000.0, 1.0, 3.0, 4.0]  # last log in block 110 wins
    assert st["liquidity"].tolist() == [50.0, 10.0, 30.0, 40.0]
    assert st["tick"].tolist() == [-1, 1, 3, 4]
    assert st["age"].tolist() == [0, 0, 15, 10]
    assert st["from_init"].tolist() == [True, False, False, False]


def test_state_series_no_swaps_keeps_init():
    st = state_series(None, INIT, np.array([100, 125]), start=100)
    assert st["sqrt_price_x96"].tolist() == [1000.0, 1000.0]
    assert st["age"].tolist() == [0, 25] and st["from_init"].all()


def test_price0_in_1_decimals():
    # USDC(6)/WETH(18) at 1 ETH = 4000 USDC: price0_in_1 = 1/4000 WETH per USDC
    raw = (1 / 4000) * 10 ** (18 - 6)
    sp = np.sqrt(raw) * 2**96
    assert price0_in_1(sp, 6, 18) == pytest.approx(1 / 4000, rel=1e-12)
