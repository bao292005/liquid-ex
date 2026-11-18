"""Price impact of a Uniswap v3 sale inside ONE tick range (prereg §4), vectorised numpy.

Raw units throughout: ``sqrtP = sqrtPriceX96 / 2^96`` is sqrt(raw token1 per raw token0), ``L`` the
in-range liquidity. Selling ``dx`` raw token0 with fee ``f``::

    dx' = dx(1-f);  sqrtP' = L·sqrtP / (L + dx'·sqrtP);  dy = L(sqrtP - sqrtP');  impact = 1 - dy/(dx·P)

Selling token1 is symmetric: ``sqrtP' = sqrtP + dy'/L``, ``dx = L(1/sqrtP - 1/sqrtP')``,
``impact = 1 - dx·P/dy``. Impact is a ratio, so decimals only enter when turning human amounts into
raw ones (``to_raw``). ``sell0``/``sell1``/``impact_sell`` assume ``L`` constant over the whole move
(one tick range; not a bound once the move leaves it). :func:`swap_exact_in` runs the full loop with
tick crossing (``liquidityNet``) from a tick profile.
"""

from __future__ import annotations

import numpy as np

Q96 = float(2**96)


def to_raw(amount, decimals: int):
    """Human token amount -> raw units (float)."""
    return np.asarray(amount, dtype=np.float64) * 10.0**decimals


def sell0(dx_raw, sqrt_price_x96, liquidity, fee_ppm):
    """Sell token0 into the pool. Returns ``(dy_raw received, sqrtPriceX96 after, impact)``."""
    dx = np.asarray(dx_raw, dtype=np.float64)
    sp = np.asarray(sqrt_price_x96, dtype=np.float64) / Q96
    L = np.asarray(liquidity, dtype=np.float64)
    f = np.asarray(fee_ppm, dtype=np.float64) / 1e6
    dxe = dx * (1.0 - f)
    sp_new = L * sp / (L + dxe * sp)
    dy = dxe * sp * sp * L / (L + dxe * sp)  # = L(sqrtP - sqrtP'), no cancellation for tiny dx
    with np.errstate(invalid="ignore", divide="ignore"):
        impact = np.where(dx > 0, 1.0 - dy / (dx * sp * sp), f)
    return dy, sp_new * Q96, impact


def sell1(dy_raw, sqrt_price_x96, liquidity, fee_ppm):
    """Sell token1 into the pool. Returns ``(dx_raw received, sqrtPriceX96 after, impact)``."""
    dy = np.asarray(dy_raw, dtype=np.float64)
    sp = np.asarray(sqrt_price_x96, dtype=np.float64) / Q96
    L = np.asarray(liquidity, dtype=np.float64)
    f = np.asarray(fee_ppm, dtype=np.float64) / 1e6
    dye = dy * (1.0 - f)
    sp_new = sp + dye / L
    dx = dye / (sp * sp_new)  # = L(1/sqrtP - 1/sqrtP'), no cancellation for tiny dy
    with np.errstate(invalid="ignore", divide="ignore"):
        impact = np.where(dy > 0, 1.0 - dx * sp * sp / dy, f)
    return dx, sp_new * Q96, impact


def impact_sell(token_is0, amount_raw, sqrt_price_x96, liquidity, fee_ppm):
    """Impact of selling ``amount_raw`` of token0 (``token_is0`` True) or token1 (False)."""
    if token_is0:
        return sell0(amount_raw, sqrt_price_x96, liquidity, fee_ppm)[2]
    return sell1(amount_raw, sqrt_price_x96, liquidity, fee_ppm)[2]


def sqrt_at_tick(tick) -> float:
    """``sqrt(1.0001^tick)`` (unscaled, i.e. sqrtPriceX96 / 2^96)."""
    return 1.0001 ** (tick / 2.0)


def swap_exact_in(zero_for_one: bool, amount_in_raw: float, sqrt_price_x96: float, liquidity: float,
                  tick: int, fee_ppm: int, ticks, nets, cover_lo: int, cover_hi: int) -> dict:  # fmt: skip
    """Exact-input swap with tick crossing (the v3 swap loop, float64).

    ``ticks`` (sorted ascending) / ``nets`` = initialized ticks and their ``liquidityNet`` from the tick
    profile, which covers ticks ``[cover_lo, cover_hi]``. Crossing down subtracts ``liquidityNet``, crossing
    up adds it. Past the last known tick the remainder trades at the current ``L``; ``beyond`` is True when
    the final price leaves the covered range (result then rests on an assumption).

    Returns ``{out, sqrt_price_x96, liquidity, crossed, beyond, impact}`` with ``impact`` as in :func:`sell0`.
    """
    f = fee_ppm / 1e6
    sp0 = sp = sqrt_price_x96 / Q96
    L = float(liquidity)
    rem = float(amount_in_raw)
    out = 0.0
    crossed = 0
    ticks = np.asarray(ticks)
    nets = np.asarray(nets, dtype=np.float64)
    i = int(np.searchsorted(ticks, tick, side="right")) - (1 if zero_for_one else 0)
    while rem > 0:
        has_next = 0 <= i < len(ticks)
        sp_t = sqrt_at_tick(int(ticks[i])) if has_next else None
        if L <= 0:  # empty range: jump to the next tick for free
            if not has_next:
                break
            sp = sp_t
        else:
            if zero_for_one:
                need = L * (1.0 / sp_t - 1.0 / sp) if has_next else np.inf
            else:
                need = L * (sp_t - sp) if has_next else np.inf
            need = max(need, 0.0)
            net_in = rem * (1.0 - f)
            if net_in < need:  # stops inside this range: stable closed forms of sell0/sell1
                if zero_for_one:
                    out += net_in * sp * sp * L / (L + net_in * sp)
                    sp = L * sp / (L + net_in * sp)
                else:
                    sp_new = sp + net_in / L
                    out += net_in / (sp * sp_new)
                    sp = sp_new
                rem = 0.0
                break
            out += L * (sp - sp_t) if zero_for_one else L * (1.0 / sp - 1.0 / sp_t)
            rem -= need / (1.0 - f)
            sp = sp_t
        L += -nets[i] if zero_for_one else nets[i]
        crossed += 1
        i += -1 if zero_for_one else 1
    # ran out of known liquidity (unfilled) or ended outside the profile -> rests on an assumption
    beyond = bool(rem > 0 or sp < sqrt_at_tick(cover_lo) or sp > sqrt_at_tick(cover_hi + 1))
    p0 = sp0 * sp0
    spent = amount_in_raw - rem
    if spent <= 0:
        impact = f
    elif zero_for_one:
        impact = 1.0 - out / (spent * p0)
    else:
        impact = 1.0 - out * p0 / spent
    return {"out": out, "sqrt_price_x96": sp * Q96, "liquidity": L, "crossed": crossed,
            "beyond": beyond, "unfilled": rem, "impact": impact}  # fmt: skip
