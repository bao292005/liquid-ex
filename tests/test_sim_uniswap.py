"""liqex.sim.uniswap: địa chỉ pool CREATE2 và giải mã Swap (offline)."""

from __future__ import annotations

import pytest

from liqex.sim import uniswap as uni

WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"


def _word(v: int) -> bytes:
    return (v % (1 << 256)).to_bytes(32, "big")


def _swap_data(a0: int, a1: int, sqrt_p: int, liq: int, tick: int) -> str:
    return "0x" + b"".join(_word(x) for x in (a0, a1, sqrt_p, liq, tick)).hex()


def test_weth_usdc_005_is_the_famous_pool():
    pool, t0, t1 = uni.pool_address(WETH, USDC, 500)
    assert pool == "0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640"
    assert (t0, t1) == (USDC, WETH)  # USDC < WETH by address


def test_pool_address_is_order_independent_and_fee_dependent():
    assert uni.pool_address(WETH, USDC, 3000) == uni.pool_address(USDC, WETH, 3000)
    assert uni.pool_address(WETH, USDC, 3000)[0] != uni.pool_address(WETH, USDC, 500)[0]


def test_decode_swap_roundtrip_with_negative_values():
    sqrt_p, liq = 2**96 * 2000 // 3, 123456789012345678901234
    s = uni.decode_swap(_swap_data(5_000_000, -(10**18), sqrt_p, liq, -201234))
    assert (s.amount0, s.amount1) == (5_000_000, -(10**18))
    assert (s.sqrt_price_x96, s.liquidity, s.tick) == (sqrt_p, liq, -201234)


def test_decode_swap_extremes_and_bytes_input():
    sqrt_p, liq = 2**160 - 1, 2**128 - 1
    hexd = _swap_data(-(2**255), 2**255 - 1, sqrt_p, liq, 887272)
    for data in (hexd, hexd[2:], bytes.fromhex(hexd[2:])):
        s = uni.decode_swap(data)
        assert s.amount0 == -(2**255) and s.amount1 == 2**255 - 1
        assert s.sqrt_price_x96 == sqrt_p and s.liquidity == liq and s.tick == 887272


def test_decode_swap_rejects_wrong_length():
    with pytest.raises(ValueError):
        uni.decode_swap("0x" + "00" * 159)
