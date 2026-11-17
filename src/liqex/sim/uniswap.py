"""Uniswap v3 helpers for the price-impact input (prereg §4): pool address (CREATE2) and Swap log decoding.

No impact formula here yet. Everything is offline and pure.
"""

from __future__ import annotations

from dataclasses import dataclass

from eth_utils import keccak, to_checksum_address

FACTORY = "0x1F98431c8aD98523631AE4a59f267346ea31F984"
POOL_INIT_CODE_HASH = "0xe34f199b19b2b4f47f68442619d555527d244f78a3297ea89325f843f87b8b54"
SWAP_TOPIC0 = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
FEE_TIERS = (100, 500, 3000, 10000)


def _addr_word(addr: str) -> bytes:
    return bytes(12) + bytes.fromhex(addr.removeprefix("0x").removeprefix("0X"))


def pool_address(token_a: str, token_b: str, fee: int) -> tuple[str, str, str]:
    """``(pool, token0, token1)`` of the v3 pool, checksummed; tokens are sorted by address.

    ``pool = keccak(0xff ++ factory ++ salt ++ init_code_hash)[12:]`` with
    ``salt = keccak(abi.encode(token0, token1, fee))`` (``PoolAddress.computeAddress``).
    """
    t0, t1 = sorted((to_checksum_address(token_a), to_checksum_address(token_b)), key=str.lower)
    salt = keccak(_addr_word(t0) + _addr_word(t1) + fee.to_bytes(32, "big"))
    raw = keccak(b"\xff" + bytes.fromhex(FACTORY[2:]) + salt + bytes.fromhex(POOL_INIT_CODE_HASH[2:]))
    return to_checksum_address(raw[12:]), t0, t1


@dataclass(frozen=True)
class Swap:
    """Decoded ``Swap`` event data (sender and recipient are indexed topics, not in ``data``)."""

    amount0: int  # int256, pool's view: > 0 token0 paid into the pool
    amount1: int  # int256
    sqrt_price_x96: int  # uint160, price after the swap
    liquidity: int  # uint128, in-range liquidity after the swap
    tick: int  # int24, tick after the swap


def _signed(word: bytes, bits: int) -> int:
    """Two's complement value of the low ``bits`` of a 32-byte abi word (abi sign-extends)."""
    v = int.from_bytes(word, "big") & ((1 << bits) - 1)
    return v - (1 << bits) if v >> (bits - 1) else v


def decode_swap(data: str | bytes) -> Swap:
    """Decode the 160-byte ``data`` of a Swap log (hex string with/without 0x, or bytes)."""
    raw = bytes.fromhex(data.removeprefix("0x")) if isinstance(data, str) else bytes(data)
    if len(raw) != 160:
        raise ValueError(f"Swap data must be 160 bytes, got {len(raw)}")
    w = [raw[i : i + 32] for i in range(0, 160, 32)]
    return Swap(
        amount0=_signed(w[0], 256),
        amount1=_signed(w[1], 256),
        sqrt_price_x96=int.from_bytes(w[2], "big"),
        liquidity=int.from_bytes(w[3], "big"),
        tick=_signed(w[4], 24),
    )
