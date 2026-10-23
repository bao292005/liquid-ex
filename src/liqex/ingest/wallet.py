"""Find every liquidation of one wallet inside a block window.

Free RPC tiers cap ``eth_getLogs`` at ~10-100 blocks per call *even when filtering by user*, so
scanning a wallet's full history (millions of blocks) is not feasible. The search is therefore
window-based, and the window is always shown to the user: "no result" means "none in this window",
never "never liquidated".

The scan fetches the pool's unfiltered ``LiquidationCall`` logs and filters by user locally. That
keeps the cache key the same as the cohort scans, so any window scanned before returns instantly.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from liqex.chain.logs import fetch_logs
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import LIQUIDATION_CALL_V3_TOPIC, V3Market
from liqex.ingest.v3_liquidations import LiquidationEvent, decode_liquidation_call

GRID = 100
"""Scans start on multiples of this offset from the window start, so cache entries line up."""
SLICE = 1_000
"""Blocks per progress step (a multiple of :data:`GRID`)."""
BLOCKS_PER_DAY = 7_200

_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


@dataclass(frozen=True)
class Window:
    label: str
    from_block: int
    to_block: int

    @property
    def blocks(self) -> int:
        return self.to_block - self.from_block + 1


PRESET_WINDOWS: tuple[Window, ...] = (
    Window("2025-10 cascade", 23_536_461, 23_557_920),
    Window("2025-12 quiet period", 23_914_921, 23_957_250),
    Window("2026-01/02 cascade", 24_351_128, 24_394_065),
    Window("2026-03 wstETH oracle incident", 24_626_631, 24_628_121),
)
"""Windows already scanned for the cohort study; their logs are in the local cache."""


def valid_address(text: str) -> bool:
    return bool(_ADDRESS.match(text.strip()))


def recent_window(head_block: int, days: int) -> Window:
    """The last ``days`` days, with the end rounded down so repeated searches share a cache."""
    end = head_block // SLICE * SLICE
    start = end - days * BLOCKS_PER_DAY + 1
    return Window(f"last {days} days", start, end)


def _user_topic(user: str) -> str:
    return "0x" + user.lower().removeprefix("0x").rjust(64, "0")


def find_liquidations(
    rpc: ArchiveRpc,
    market: V3Market,
    user: str,
    window: Window,
    progress: Callable[[float], None] | None = None,
) -> list[LiquidationEvent]:
    """Liquidations of ``user`` on ``market`` inside ``window``, oldest first."""
    if not valid_address(user):
        raise ValueError("not a 20-byte hex address")
    wanted = _user_topic(user)
    found: list[LiquidationEvent] = []
    lo = window.from_block
    while lo <= window.to_block:
        hi = min(lo + SLICE - 1, window.to_block)
        logs = fetch_logs(
            rpc, market.pool, [LIQUIDATION_CALL_V3_TOPIC], lo, hi, url=rpc.fallback_url
        )
        found += [
            decode_liquidation_call(log) for log in logs if log["topics"][3].lower() == wanted
        ]
        lo = hi + 1
        if progress:
            progress(min((lo - window.from_block) / window.blocks, 1.0))
    return found
