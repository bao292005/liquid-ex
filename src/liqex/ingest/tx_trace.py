"""Recover the oracle prices a transaction actually saw.

Why this exists: a liquidation is routinely preceded, *in the same block*, by an
oracle update that pushes the position under water. End-of-block ``N-1`` state then
shows a healthy position (observed: HF 1.0023 one block before a liquidation), and
end-of-block ``N`` state is post-liquidation. Neither is the price the pool used.

The ground truth is the pool's own ``getAssetPrice`` calls inside the liquidation
transaction, which ``callTracer`` exposes. Free Alchemy has no ``debug_*`` methods;
the dRPC fallback does, so traces are pinned to ``rpc.fallback_url``.
"""

from __future__ import annotations

from liqex.chain.abi import selector
from liqex.chain.rpc import ArchiveRpc, RpcError

_GET_ASSET_PRICE = "0x" + selector("getAssetPrice(address)").hex()
_GET_RESERVE_PRICE = "0x" + selector("getReservePrice(uint256)").hex()


class InconsistentTracePrices(RpcError):
    """The pool read two different prices for one asset inside a single tx."""


def trace_transaction(rpc: ArchiveRpc, tx_hash: str) -> dict:
    if not rpc.fallback_url:
        raise RpcError("debug_traceTransaction needs FALLBACK_RPC_URL (Alchemy free has none)")
    return rpc.request(
        "debug_traceTransaction", [tx_hash, {"tracer": "callTracer"}], url=rpc.fallback_url
    )


def _walk(call: dict):
    yield call
    for child in call.get("calls", ()):
        yield from _walk(child)


def oracle_prices_in_trace(trace: dict, oracle: str) -> dict[str, int]:
    """``asset (lowercase) -> price`` for every ``oracle.getAssetPrice`` call in the trace.

    Reverted calls are skipped. All reads of one asset within one tx see one block
    state, so differing values mean the trace was misread and is a hard error.
    """
    prices: dict[str, int] = {}
    for call in _walk(trace):
        if (call.get("to") or "").lower() != oracle.lower():
            continue
        data = call.get("input", "")
        if not data.startswith(_GET_ASSET_PRICE) or call.get("error") or not call.get("output"):
            continue
        asset = "0x" + data[-40:].lower()
        price = int(call["output"], 16)
        if prices.setdefault(asset, price) != price:
            raise InconsistentTracePrices(f"{asset}: {prices[asset]} vs {price} inside one tx")
    return prices


def oracle_prices_in_tx(rpc: ArchiveRpc, tx_hash: str, oracle: str) -> dict[str, int]:
    return oracle_prices_in_trace(trace_transaction(rpc, tx_hash), oracle)


def reserve_prices_in_trace(trace: dict, oracle: str) -> dict[int, int]:
    """V4 variant: ``reserveId -> price`` for every ``oracle.getReservePrice`` call."""
    prices: dict[int, int] = {}
    for call in _walk(trace):
        if (call.get("to") or "").lower() != oracle.lower():
            continue
        data = call.get("input", "")
        if not data.startswith(_GET_RESERVE_PRICE) or call.get("error") or not call.get("output"):
            continue
        reserve_id = int(data[10:74], 16)
        price = int(call["output"], 16)
        if prices.setdefault(reserve_id, price) != price:
            raise InconsistentTracePrices(f"reserve {reserve_id}: {prices[reserve_id]} vs {price}")
    return prices
