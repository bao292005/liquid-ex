"""Archive RPC client: cached historical ``eth_call`` with retry and fallback.

Deliberately speaks raw JSON-RPC rather than going through web3's contract layer so
that every call has a stable ``(block, to, calldata)`` cache key. ABI encoding and
decoding is done with ``eth_abi`` directly in :mod:`liqex.chain.abi`.
"""

from __future__ import annotations

import itertools
import os
import random
import time

import requests

from liqex.chain.cache import MISS, CallCache


class RpcError(RuntimeError):
    pass


class TxNotFoundError(RpcError):
    """The node has no such transaction (wrong network, wrong hash, or not mined yet)."""


class RevertError(RpcError):
    """The node executed the call and it reverted. Not retryable."""


class InvalidRequestError(RpcError):
    """The node rejected the request itself (e.g. block range over the plan limit).

    Deterministic, so retrying the identical request is pointless; the caller must
    change the request (typically by narrowing the range).
    """


# JSON-RPC error codes that mean "the call ran and reverted" rather than
# "the request failed". Retrying these is pointless.
_REVERT_CODES = {3, -32015}
# -32600/-32602: invalid request/params (Alchemy range cap); 35: drpc free-plan range cap.
_INVALID_CODES = {-32600, -32602, 35}
_RETRY_STATUS = {429, 500, 502, 503, 504}


class ArchiveRpc:
    def __init__(
        self,
        url: str | None = None,
        fallback_url: str | None = None,
        cache: CallCache | None = None,
        max_retries: int = 5,
    ) -> None:
        self.url = url or os.environ.get("ALCHEMY_RPC_URL") or os.environ.get("RPC_URL")
        if not self.url:
            raise RpcError("Set ALCHEMY_RPC_URL (see .env.example)")
        self.fallback_url = fallback_url or os.environ.get("FALLBACK_RPC_URL")
        self.cache = cache if cache is not None else CallCache()
        self.max_retries = max_retries
        self._ids = itertools.count(1)
        self._session = requests.Session()
        self.stats = {"calls": 0, "cache_hits": 0, "rpc_requests": 0, "retries": 0}

    # -- transport --------------------------------------------------------

    def _post(self, payload: dict, url: str) -> dict:
        resp = self._session.post(url, json=payload, timeout=60)
        if resp.status_code in _RETRY_STATUS:
            raise RpcError(f"HTTP {resp.status_code}")
        if resp.status_code == 400:
            # Providers return their JSON-RPC error object under HTTP 400; surface it
            # so the caller sees the real reason instead of a bare HTTPError.
            try:
                return resp.json()
            except ValueError:
                pass
        resp.raise_for_status()
        return resp.json()

    def request(self, method: str, params: list, url: str | None = None):
        """Single JSON-RPC request with exponential backoff and fallback endpoint.

        ``url`` pins the request to one endpoint (no fallback), for callers that know
        which provider tolerates the query shape.
        """
        payload = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        urls = [url] if url else [self.url] + ([self.fallback_url] if self.fallback_url else [])
        last: Exception | None = None

        for attempt in range(self.max_retries):
            url = urls[min(attempt, len(urls) - 1)] if attempt else urls[0]
            try:
                self.stats["rpc_requests"] += 1
                body = self._post(payload, url)
            except (requests.RequestException, RpcError) as exc:
                last = exc
            else:
                err = body.get("error")
                if err is None:
                    return body["result"]
                if err.get("code") in _REVERT_CODES or "revert" in str(err.get("message", "")):
                    raise RevertError(f"{method} reverted: {err}")
                if err.get("code") in _INVALID_CODES:
                    raise InvalidRequestError(f"{method}: {err}")
                last = RpcError(f"{method}: {err}")

            self.stats["retries"] += 1
            time.sleep(min(2**attempt * 0.4, 8.0) * (0.75 + random.random() * 0.5))

        raise RpcError(f"{method} failed after {self.max_retries} attempts: {last}")

    # -- cached reads -----------------------------------------------------

    def call(self, to_addr: str, calldata: str, block: int) -> bytes:
        """``eth_call`` at a historical block, cached permanently.

        ``block`` must be a concrete number, never "latest": caching a moving
        target would silently poison every downstream computation.
        """
        if not isinstance(block, int):
            raise TypeError("block must be a concrete block number, not a tag")

        self.stats["calls"] += 1
        cached = self.cache.get_call(block, to_addr, calldata)
        if cached is not MISS:
            self.stats["cache_hits"] += 1
            return cached or b""

        result = self.request("eth_call", [{"to": to_addr, "data": calldata}, hex(block)])
        raw = bytes.fromhex(result[2:]) if result and result != "0x" else b""
        self.cache.put_call(block, to_addr, calldata, raw or None)
        return raw

    def call_at_time(self, to_addr: str, calldata: str, block: int, timestamp: int) -> bytes:
        """``eth_call`` on the state of ``block`` but with ``block.timestamp`` overridden.

        Lets a view function evaluate interest accrual at the timestamp of the block a tx
        actually executed in (N), using the state before it (N-1). Verified on Alchemy and
        dRPC. Cached permanently under a key that includes the timestamp.
        """
        key = f"{calldata}@t={timestamp}"
        self.stats["calls"] += 1
        cached = self.cache.get_call(block, to_addr, key)
        if cached is not MISS:
            self.stats["cache_hits"] += 1
            return cached or b""

        result = self.request(
            "eth_call",
            [{"to": to_addr, "data": calldata}, hex(block), {}, {"time": hex(timestamp)}],
        )
        raw = bytes.fromhex(result[2:]) if result and result != "0x" else b""
        self.cache.put_call(block, to_addr, key, raw or None)
        return raw

    def block_number(self) -> int:
        return int(self.request("eth_blockNumber", []), 16)

    def get_block_timestamp(self, block: int) -> int:
        body = self.request("eth_getBlockByNumber", [hex(block), False])
        return int(body["timestamp"], 16)

    def get_transaction_receipt(self, tx_hash: str) -> dict:
        receipt = self.request("eth_getTransactionReceipt", [tx_hash])
        if receipt is None:
            raise TxNotFoundError(f"No receipt for {tx_hash} (wrong network or pending?)")
        return receipt

    def get_transaction(self, tx_hash: str) -> dict:
        tx = self.request("eth_getTransactionByHash", [tx_hash])
        if tx is None:
            raise TxNotFoundError(f"No transaction {tx_hash}")
        return tx
