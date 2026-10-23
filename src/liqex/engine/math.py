"""Exact ports of Aave's fixed-point arithmetic.

Liquidation outputs are compared against on-chain values wei-for-wei, so rounding
direction is not a detail. The two protocol versions differ:

* **V3** (``aave-v3-origin/src/contracts/protocol/libraries/math/``) defaults to
  *round-half-up* (``percentMul``, ``rayMul``, ``wadMul`` all add half the
  denominator before dividing) and offers explicit ``*Ceil`` / ``*Floor`` variants.
* **V4** (``aave-v4/src/libraries/math/``) dropped half-up entirely; every operation
  states its direction (``percentMulDown`` / ``percentMulUp``, ``rayMulDown`` ...).

Mixing the two is the single most likely source of off-by-one divergence, so the
functions here keep the version in their name and never share an implementation.
"""

from __future__ import annotations

PERCENTAGE_FACTOR = 10**4
HALF_PERCENTAGE_FACTOR = 5 * 10**3
WAD = 10**18
HALF_WAD = 5 * 10**17
RAY = 10**27
HALF_RAY = 5 * 10**26

# Health factor at and below which a V3/V4 position is liquidatable.
HEALTH_FACTOR_LIQUIDATION_THRESHOLD = WAD


# --------------------------------------------------------------------------
# Direction-explicit primitives (shared building blocks)
# --------------------------------------------------------------------------


def mul_div_down(a: int, b: int, c: int) -> int:
    """``floor(a * b / c)``. Matches V4 ``MathUtils.mulDivDown``."""
    return (a * b) // c


def mul_div_up(a: int, b: int, c: int) -> int:
    """``ceil(a * b / c)``. Matches V4 ``MathUtils.mulDivUp`` and OZ ``Rounding.Ceil``."""
    return -((-a * b) // c)


def div_up(a: int, b: int) -> int:
    """``ceil(a / b)``. Matches V4 ``MathUtils.divUp``."""
    return -(-a // b)


def zero_floor_sub(a: int, b: int) -> int:
    """``max(a - b, 0)``. Matches V4 ``MathUtils.zeroFloorSub``."""
    return a - b if a > b else 0


# --------------------------------------------------------------------------
# Aave V3 math
# --------------------------------------------------------------------------


def v3_percent_mul(value: int, percentage: int) -> int:
    """``PercentageMath.percentMul`` - rounds half up."""
    return (value * percentage + HALF_PERCENTAGE_FACTOR) // PERCENTAGE_FACTOR


def v3_percent_mul_ceil(value: int, percentage: int) -> int:
    return mul_div_up(value, percentage, PERCENTAGE_FACTOR)


def v3_percent_mul_floor(value: int, percentage: int) -> int:
    return mul_div_down(value, percentage, PERCENTAGE_FACTOR)


def v3_percent_div(value: int, percentage: int) -> int:
    """``PercentageMath.percentDiv`` - rounds half up."""
    return (value * PERCENTAGE_FACTOR + percentage // 2) // percentage


def v3_percent_div_ceil(value: int, percentage: int) -> int:
    return mul_div_up(value, PERCENTAGE_FACTOR, percentage)


def v3_percent_div_floor(value: int, percentage: int) -> int:
    return mul_div_down(value, PERCENTAGE_FACTOR, percentage)


def v3_ray_mul(a: int, b: int) -> int:
    """``WadRayMath.rayMul`` - rounds half up. Used for scaledBalance * index."""
    return (a * b + HALF_RAY) // RAY


def v3_ray_mul_ceil(a: int, b: int) -> int:
    return mul_div_up(a, b, RAY)


def v3_ray_mul_floor(a: int, b: int) -> int:
    return mul_div_down(a, b, RAY)


def v3_ray_div(a: int, b: int) -> int:
    """``WadRayMath.rayDiv`` - rounds half up."""
    return (a * RAY + b // 2) // b


def v3_ray_div_ceil(a: int, b: int) -> int:
    return mul_div_up(a, RAY, b)


def v3_ray_div_floor(a: int, b: int) -> int:
    return mul_div_down(a, RAY, b)


def v3_wad_mul(a: int, b: int) -> int:
    return (a * b + HALF_WAD) // WAD


def v3_wad_div(a: int, b: int) -> int:
    return (a * WAD + b // 2) // b


def ray_to_wad(a: int) -> int:
    """``WadRayMath.rayToWad`` - rounds half up over the 1e9 scale gap."""
    ratio = RAY // WAD
    return (a + ratio // 2) // ratio


def wad_to_ray(a: int) -> int:
    return a * (RAY // WAD)


# --------------------------------------------------------------------------
# Aave V4 math
# --------------------------------------------------------------------------


def v4_percent_mul_down(value: int, percentage: int) -> int:
    return mul_div_down(value, percentage, PERCENTAGE_FACTOR)


def v4_percent_mul_up(value: int, percentage: int) -> int:
    return mul_div_up(value, percentage, PERCENTAGE_FACTOR)


def v4_percent_div_down(value: int, percentage: int) -> int:
    return mul_div_down(value, PERCENTAGE_FACTOR, percentage)


def v4_percent_div_up(value: int, percentage: int) -> int:
    return mul_div_up(value, PERCENTAGE_FACTOR, percentage)


def v4_ray_mul_down(a: int, b: int) -> int:
    return mul_div_down(a, b, RAY)


def v4_ray_mul_up(a: int, b: int) -> int:
    return mul_div_up(a, b, RAY)


def v4_ray_div_down(a: int, b: int) -> int:
    return mul_div_down(a, RAY, b)


def v4_ray_div_up(a: int, b: int) -> int:
    return mul_div_up(a, RAY, b)


def v4_wad_mul_down(a: int, b: int) -> int:
    return mul_div_down(a, b, WAD)


def v4_wad_mul_up(a: int, b: int) -> int:
    return mul_div_up(a, b, WAD)


def v4_wad_div_down(a: int, b: int) -> int:
    return mul_div_down(a, WAD, b)


def v4_wad_div_up(a: int, b: int) -> int:
    return mul_div_up(a, WAD, b)


def to_wad(a: int) -> int:
    """``WadRayMath.toWad`` - lift a plain integer into WAD scale."""
    return a * WAD


def to_ray(a: int) -> int:
    return a * RAY


def from_wad_down(a: int) -> int:
    return a // WAD


def from_ray_down(a: int) -> int:
    return a // RAY


def from_ray_up(a: int) -> int:
    """``WadRayMath.fromRayUp``."""
    return div_up(a, RAY)


def bps_to_wad(a: int) -> int:
    """``WadRayMath.bpsToWad``: 10500 bps -> 1.05e18."""
    return a * (WAD // PERCENTAGE_FACTOR)


def bps_to_ray(a: int) -> int:
    return a * (RAY // PERCENTAGE_FACTOR)


def round_ray_up(a: int) -> int:
    """``WadRayMath.roundRayUp``: round up to the next whole RAY unit."""
    return div_up(a, RAY) * RAY


# --------------------------------------------------------------------------
# Presentation helpers (never feed these back into protocol math)
# --------------------------------------------------------------------------


def wad_to_float(a: int) -> float:
    return a / WAD


def base_to_usd(a: int) -> float:
    """Aave base currency on Ethereum is USD with 8 decimals."""
    return a / 10**8
