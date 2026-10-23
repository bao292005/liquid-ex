"""Chunked, cached ``eth_getLogs`` that adapts to the provider's range cap.

Free RPC tiers cap the block range per request, and the cap differs by provider and
changes over time (measured Oct 2026: Alchemy free = 10 blocks, dRPC free = ~100).
A request over the cap is rejected deterministically, so the window is narrowed
rather than retried. The narrowed size is remembered for the rest of the scan, so
discovering the cap costs a handful of requests, not one failure per window.
"""

from __future__ import annotations

import json
import re

from liqex.chain.rpc import ArchiveRpc, InvalidRequestError

DEFAULT_CHUNK = 100
"""Starting window. Works on dRPC free; Alchemy free will narrow it from its hint."""

_RANGE_HINT = re.compile(r"up to a (\d+) block range")


def fetch_logs(
    rpc: ArchiveRpc,
    address: str | list[str],
    topics: list,
    from_block: int,
    to_block: int,
    chunk: int = DEFAULT_CHUNK,
    url: str | None = None,
) -> list[dict]:
    """Fetch logs over ``[from_block, to_block]`` inclusive.

    ``url`` pins the scan to one endpoint (no fallback). Only single-address +
    single-topic0 queries are cached, since that is the shape of every ingest query
    and it keeps the cache key unambiguous.
    """
    out: list[dict] = []
    cacheable = isinstance(address, str) and len(topics) == 1 and isinstance(topics[0], str)

    limit = max(chunk, 1)
    lo = from_block
    while lo <= to_block:
        hi = min(lo + limit - 1, to_block)

        if cacheable:
            hit = rpc.cache.get_logs(address, topics[0], lo, hi)
            if hit is not None:
                out.extend(json.loads(hit))
                lo = hi + 1
                continue

        params = {
            "fromBlock": hex(lo),
            "toBlock": hex(hi),
            "address": address,
            "topics": topics,
        }
        try:
            logs = rpc.request("eth_getLogs", [params], url=url)
        except InvalidRequestError as exc:
            span = hi - lo + 1
            if span == 1:
                raise
            hinted = _RANGE_HINT.search(str(exc))
            limit = min(int(hinted.group(1)), span - 1) if hinted else span // 2
            limit = max(limit, 1)
            continue

        if cacheable:
            rpc.cache.put_logs(address, topics[0], lo, hi, json.dumps(logs))
        out.extend(logs)
        lo = hi + 1

    out.sort(key=lambda log: (int(log["blockNumber"], 16), int(log["logIndex"], 16)))
    return out


def decode_nonindexed(types: list[str], data: str) -> tuple:
    from liqex.chain.abi import decode_result

    return decode_result(types, bytes.fromhex(data[2:]))
