import numpy as np
import pytest
from eth_abi import encode as abi_encode

from liqex.sim.uni_impact import Q96, sell0, sell1, sqrt_at_tick, swap_exact_in
from liqex.sim.uni_state import (
    bitmap_words,
    decode_aggregate3,
    encode_aggregate3,
    ticks_in_word,
    word_cover,
)


def test_bitmap_words_negative_ticks_floor():
    # spacing 60, tick -200000: compressed range floor((-200954)/60)=-3350 .. floor(-199046/60)=-3318
    w = bitmap_words(-200000, 60)
    assert (w.start, w.stop - 1) == (-3350 >> 8, -3318 >> 8) == (-14, -13)
    lo, hi = word_cover(w, 60)
    assert lo <= -200954 and hi >= -199046


def test_bitmap_words_spacing1_spans_several_words():
    w = bitmap_words(0, 1)
    assert (w.start, w.stop - 1) == (-4, 3)  # -954>>8 = -4, 954>>8 = 3


def test_ticks_in_word():
    assert ticks_in_word(-1, (1 << 255) | 1, 60) == [-256 * 60, -60]
    assert ticks_in_word(2, 0b101, 10) == [5120, 5140]


def test_aggregate3_roundtrip_shape():
    cd = encode_aggregate3([("0x" + "11" * 20, "0x1a686502")])
    assert cd.startswith("0x82ad56cb")
    raw = abi_encode(["(bool,bytes)[]"], [[(True, b"\x01" * 32), (False, b"")]])
    assert decode_aggregate3(raw) == [b"\x01" * 32, None]

T0 = 0  # current tick; sqrtP = 1 at tick 0 -> start slightly inside range [0, 60)
SP = sqrt_at_tick(30) * Q96
TICKS = np.array([-120, -60, 0, 60, 120])
NETS = np.array([500.0, 300.0, 200.0, -200.0, -800.0])  # L in [0,60) = 1000 (500+300+200)
L0 = 1000.0


def _swap(z41, amt, fee=3000):
    return swap_exact_in(z41, amt, SP, L0, 30, fee, TICKS, NETS, -120, 179)


@pytest.mark.parametrize("z41", [True, False])
def test_small_swap_matches_single_range(z41):
    r = _swap(z41, 0.5)
    ref = (sell0 if z41 else sell1)(0.5, SP, L0, 3000)
    assert r["crossed"] == 0 and not r["beyond"]
    assert r["out"] == pytest.approx(float(ref[0]), rel=1e-12)
    assert r["sqrt_price_x96"] == pytest.approx(float(ref[1]), rel=1e-12)


def test_cross_down_two_ticks_by_hand():
    sp, s0, sm60 = sqrt_at_tick(30), sqrt_at_tick(0), sqrt_at_tick(-60)
    leg1 = 1000 * (1 / s0 - 1 / sp)  # net token0 to reach tick 0 with L=1000
    leg2 = 800 * (1 / sm60 - 1 / s0)  # crossing 0 down: L = 1000 - 200
    extra = 1.0
    gross = (leg1 + leg2 + extra) / 0.997
    r = _swap(True, gross)
    L3 = 800 - 300  # crossing -60 down
    sp_end = L3 * sm60 / (L3 + extra * sm60)
    want = 1000 * (sp - s0) + 800 * (s0 - sm60) + L3 * (sm60 - sp_end)
    assert r["crossed"] == 2 and r["liquidity"] == pytest.approx(500)
    assert r["out"] == pytest.approx(want, rel=1e-10)
    assert r["sqrt_price_x96"] / Q96 == pytest.approx(sp_end, rel=1e-12)


def test_cross_up_adds_net():
    sp, s60 = sqrt_at_tick(30), sqrt_at_tick(60)
    gross = (1000 * (s60 - sp) + 0.1) / 0.997
    r = _swap(False, gross)
    assert r["crossed"] == 1 and r["liquidity"] == pytest.approx(800)  # 1000 + (-200)


def test_beyond_profile_flagged_and_impact_grows():
    small, big = _swap(True, 1.0), _swap(True, 1e6)
    assert big["beyond"] and not small["beyond"]
    assert big["unfilled"] > 0 and big["liquidity"] == pytest.approx(0)  # all known L crossed
    assert big["impact"] > small["impact"] > 0.003
    up = _swap(False, 1e6)  # above 120 L stays 0 too -> unfilled
    assert up["beyond"] and up["crossed"] == 2
