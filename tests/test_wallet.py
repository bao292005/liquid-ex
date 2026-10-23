from __future__ import annotations

import pytest
from eth_abi import encode

from liqex.config.addresses import LIQUIDATION_CALL_V3_TOPIC, V3_CORE
from liqex.ingest.wallet import (
    BLOCKS_PER_DAY,
    GRID,
    PRESET_WINDOWS,
    SLICE,
    Window,
    find_liquidations,
    recent_window,
    valid_address,
)

USER_A = "0x" + "aa" * 20
USER_B = "0x" + "bb" * 20
ASSET = "0x" + "11" * 20


def _topic(addr: str) -> str:
    return "0x" + addr[2:].rjust(64, "0")


def _log(block: int, user: str, index: int = 0) -> dict:
    data = encode(["uint256", "uint256", "address", "bool"], [5, 6, "0x" + "22" * 20, False]).hex()
    return {
        "address": V3_CORE.pool,
        "topics": [LIQUIDATION_CALL_V3_TOPIC, _topic(ASSET), _topic(ASSET), _topic(user)],
        "data": "0x" + data,
        "transactionHash": f"0x{block:064x}",
        "blockNumber": hex(block),
        "logIndex": hex(index),
    }


class FakeCache:
    def __init__(self):
        self.store = {}

    def get_logs(self, address, topic0, lo, hi):
        return self.store.get((address, topic0, lo, hi))

    def put_logs(self, address, topic0, lo, hi, payload):
        self.store[(address, topic0, lo, hi)] = payload


class FakeRpc:
    """Serves logs for the requested range; records each request."""

    fallback_url = None

    def __init__(self, logs):
        self.logs = logs
        self.cache = FakeCache()
        self.requests = []

    def request(self, method, params, url=None):
        assert method == "eth_getLogs"
        lo, hi = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
        self.requests.append((lo, hi))
        return [log for log in self.logs if lo <= int(log["blockNumber"], 16) <= hi]


def test_valid_address():
    assert valid_address(USER_A) and valid_address(f"  {USER_A.upper().replace('0X', '0x')} ")
    assert not valid_address("0x123") and not valid_address("vitalik.eth")


def test_only_the_wallets_own_liquidations_are_returned():
    rpc = FakeRpc([_log(105, USER_A), _log(110, USER_B), _log(2_500, USER_A), _log(9_000, USER_A)])
    found = find_liquidations(rpc, V3_CORE, USER_A, Window("w", 100, 5_099))
    assert [e.block for e in found] == [105, 2_500]
    assert all(e.user.lower() == USER_A for e in found)


def test_user_match_is_case_insensitive():
    rpc = FakeRpc([_log(105, USER_A)])
    mixed = "0x" + "AA" * 20
    assert len(find_liquidations(rpc, V3_CORE, mixed, Window("w", 100, 199))) == 1


def test_scan_walks_slices_on_the_grid_and_reports_progress():
    rpc = FakeRpc([])
    seen = []
    find_liquidations(rpc, V3_CORE, USER_A, Window("w", 1_000, 3_499), progress=seen.append)
    assert seen == pytest.approx([0.4, 0.8, 1.0])
    # Requests are 100-block chunks, all starting on the window's own grid.
    assert all((lo - 1_000) % GRID == 0 for lo, _ in rpc.requests)


def test_second_search_over_the_same_window_hits_the_cache():
    rpc = FakeRpc([_log(105, USER_A)])
    window = Window("w", 100, 1_099)
    first = find_liquidations(rpc, V3_CORE, USER_A, window)
    n = len(rpc.requests)
    second = find_liquidations(rpc, V3_CORE, USER_A, window)
    assert [e.block for e in second] == [e.block for e in first]
    assert len(rpc.requests) == n  # nothing new fetched


def test_rejects_a_bad_address():
    with pytest.raises(ValueError):
        find_liquidations(FakeRpc([]), V3_CORE, "0x12", Window("w", 1, 100))


def test_recent_window_shape_and_cache_stability():
    w = recent_window(26_170_919, 3)
    assert w.to_block % SLICE == 0 and w.to_block <= 26_170_919
    assert w.blocks == 3 * BLOCKS_PER_DAY
    assert recent_window(26_170_999, 3) == w  # same window until the head crosses a slice


def test_presets_are_ordered_and_nonempty():
    assert all(w.blocks > 0 for w in PRESET_WINDOWS)
    starts = [w.from_block for w in PRESET_WINDOWS]
    assert starts == sorted(starts)
