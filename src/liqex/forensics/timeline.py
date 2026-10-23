"""Health factor of one user over the blocks leading up to a liquidation.

Each point is ``pool.getUserAccountData(user)`` at the *end* of a block. Block numbers are
derived from the liquidation block by fixed offsets (never from the chain head), so every
``eth_call`` is cacheable forever.

End-of-block state can miss what the liquidation tx itself saw: an oracle update earlier in the
same block moves prices before the liquidation runs. The chart therefore shows the tx-time
health factor (from the trace prices) separately from this series.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3Market
from liqex.engine.types import AccountData
from liqex.ingest.v3_position import read_account_data

NO_DEBT = 2**128
"""``getUserAccountData`` returns ``uint256.max`` as health factor when there is no debt."""


@dataclass(frozen=True)
class TimelinePoint:
    block: int
    blocks_before: int
    health_factor: int | None
    """WAD; ``None`` when the user had no debt at that block (nothing to be liquidated for)."""
    total_debt_base: int
    total_collateral_base: int


def timeline_blocks(liquidation_block: int, points: int, step: int) -> list[int]:
    """Oldest-first blocks ``N-1-(points-1)*step, ..., N-1-step, N-1``."""
    if points < 1 or step < 1:
        raise ValueError("points and step must be >= 1")
    blocks = [liquidation_block - 1 - k * step for k in range(points - 1, -1, -1)]
    return [b for b in blocks if b >= 0]


def blocks_below_one(points: list[TimelinePoint]) -> int | None:
    """How far back the unbroken run of ``HF < 1`` ending at the newest sample reaches.

    Returns the ``blocks_before`` of the oldest sample in that run (resolution = the sampling
    step), or ``None`` if the newest sample is not below 1.0.
    """
    reach = None
    for p in reversed(points):
        if p.health_factor is None or p.health_factor >= 10**18:
            break
        reach = p.blocks_before
    return reach


def hf_timeline(
    rpc: ArchiveRpc,
    market: V3Market,
    user: str,
    liquidation_block: int,
    *,
    points: int = 40,
    step: int = 5,
    reader: Callable[..., AccountData] = read_account_data,
) -> list[TimelinePoint]:
    """Default window: 40 samples every 5 blocks, about 40 minutes of mainnet history."""
    out = []
    for block in timeline_blocks(liquidation_block, points, step):
        data = reader(rpc, market, user, block)
        hf = data.health_factor
        out.append(
            TimelinePoint(
                block=block,
                blocks_before=liquidation_block - block,
                health_factor=None if hf >= NO_DEBT else hf,
                total_debt_base=data.total_debt_base,
                total_collateral_base=data.total_collateral_base,
            )
        )
    return out
