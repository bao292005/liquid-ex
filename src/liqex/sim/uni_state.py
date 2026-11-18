"""Uniswap v3 pool state on the price-path grid (prereg §4), offline from decoded Swap logs.

At grid block ``b`` the state is the last Swap with ``(block, log_index) <= (b, inf)``: the end-of-block
state of ``b`` as far as swaps show it. Before the first swap of the window the state is the
``init`` read by RPC (``slot0()`` + ``liquidity()`` at the window's first block); its age is then a
lower bound (``b - start``) and ``from_init`` is True. Mint/burn without a swap is not seen (§4 limit).

Prices: ``sqrtPriceX96`` and ``liquidity`` are kept as float64 (relative error ~1e-16, enough for
impact); ``price0_in_1`` gives token0 priced in token1 with token decimals applied.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from liqex.sim.uniswap import decode_swap

Q96 = float(2**96)


@dataclass(frozen=True)
class PoolSwaps:
    """Swaps of one pool, sorted by (block, log_index)."""

    blocks: np.ndarray  # int64
    sqrt_price_x96: np.ndarray  # float64
    liquidity: np.ndarray  # float64
    tick: np.ndarray  # int32


@dataclass(frozen=True)
class InitState:
    sqrt_price_x96: int
    liquidity: int
    tick: int


def swaps_from_rows(blocks, log_indexes, datas) -> PoolSwaps:
    """Decode one pool's Swap rows (any order) into sorted arrays."""
    b = np.asarray(blocks, dtype=np.int64)
    li = np.asarray(log_indexes, dtype=np.int64)
    order = np.lexsort((li, b))
    dec = [decode_swap(datas[i]) for i in order]
    return PoolSwaps(
        blocks=b[order],
        sqrt_price_x96=np.array([float(s.sqrt_price_x96) for s in dec], dtype=np.float64),
        liquidity=np.array([float(s.liquidity) for s in dec], dtype=np.float64),
        tick=np.array([s.tick for s in dec], dtype=np.int32),
    )


def load_swaps_csv(path) -> dict[str, PoolSwaps]:
    """``data/sim_uni_swaps.csv`` -> {pool address lowercase: PoolSwaps}."""
    import pandas as pd

    df = pd.read_csv(path)
    out: dict[str, PoolSwaps] = {}
    for addr, g in df.groupby("address"):
        out[str(addr).lower()] = swaps_from_rows(
            g["block_number"].to_numpy(), g["log_index"].to_numpy(), list(g["data"])
        )
    return out


def state_series(swaps: PoolSwaps | None, init: InitState, grid: np.ndarray, start: int) -> dict:
    """State of one pool at every grid block: arrays ``sqrt_price_x96, liquidity, tick, age, from_init``.

    ``swaps`` must already be restricted to the window (blocks >= ``start``); None = no swap at all.
    """
    grid = np.asarray(grid, dtype=np.int64)
    n = len(grid)
    sp = np.full(n, float(init.sqrt_price_x96))
    liq = np.full(n, float(init.liquidity))
    tick = np.full(n, init.tick, dtype=np.int32)
    age = (grid - start).astype(np.int64)
    from_init = np.ones(n, dtype=bool)
    if swaps is not None and len(swaps.blocks):
        # last swap with block <= b: blocks sorted, ties by log_index, so side="right" - 1
        idx = np.searchsorted(swaps.blocks, grid, side="right") - 1
        has = idx >= 0
        j = idx[has]
        sp[has] = swaps.sqrt_price_x96[j]
        liq[has] = swaps.liquidity[j]
        tick[has] = swaps.tick[j]
        age[has] = grid[has] - swaps.blocks[j]
        from_init[has] = False
    return {"sqrt_price_x96": sp, "liquidity": liq, "tick": tick, "age": age, "from_init": from_init}


# --- tick profile (prereg §4: tickBitmap words ±10% around price, then ticks(i).liquidityNet) -------
TICK_SPACING = {100: 1, 500: 10, 3000: 60, 10000: 200}
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
AGGREGATE3 = "aggregate3((address,bool,bytes)[])"
TICKS_PER_10PCT = 954  # ceil(ln(1.1) / ln(1.0001)) = 953.1


def bitmap_words(tick: int, spacing: int, span: int = TICKS_PER_10PCT) -> range:
    """tickBitmap word positions covering ticks ``[tick - span, tick + span]`` (compress rounds to -inf)."""
    lo = ((tick - span) // spacing) >> 8
    hi = ((tick + span) // spacing) >> 8
    return range(lo, hi + 1)


def word_cover(words: range, spacing: int) -> tuple[int, int]:
    """Inclusive tick range fully described by the fetched words."""
    return words.start * 256 * spacing, (words.stop * 256) * spacing - 1


def ticks_in_word(word: int, bitmap: int, spacing: int) -> list[int]:
    """Initialized ticks of one bitmap word (bit b set -> tick ``(word*256 + b) * spacing``)."""
    return [(word * 256 + b) * spacing for b in range(256) if bitmap >> b & 1]


def encode_aggregate3(calls: list[tuple[str, str]]) -> str:
    """Multicall3 ``aggregate3`` calldata for ``[(target, calldata hex)]`` with allowFailure=True."""
    from eth_abi import encode as abi_encode

    from liqex.chain.abi import selector

    args = [(t, True, bytes.fromhex(d.removeprefix("0x"))) for t, d in calls]
    return "0x" + (selector(AGGREGATE3) + abi_encode(["(address,bool,bytes)[]"], [args])).hex()


def decode_aggregate3(raw: bytes) -> list[bytes | None]:
    """``(bool success, bytes data)[]`` -> data, or None for a failed sub-call."""
    from liqex.chain.abi import decode_single

    return [bytes(d) if ok else None for ok, d in decode_single("(bool,bytes)[]", raw)]


def price0_in_1(sqrt_price_x96, decimals0: int, decimals1: int):
    """Human price of token0 in token1 units: ``(sqrtP/2^96)^2 · 10^(d0-d1)``."""
    r = np.asarray(sqrt_price_x96, dtype=np.float64) / Q96
    return r * r * 10.0 ** (decimals0 - decimals1)
