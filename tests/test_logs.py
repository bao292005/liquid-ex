"""``fetch_logs`` must adapt to provider range caps without retrying doomed requests."""

from __future__ import annotations

import pytest

from liqex.chain.logs import fetch_logs
from liqex.chain.rpc import InvalidRequestError

ADDR = "0x" + "11" * 20
TOPIC = "0x" + "22" * 32


class MemoryCache:
    def __init__(self) -> None:
        self.store: dict[tuple, str] = {}

    def get_logs(self, address, topic, lo, hi):
        return self.store.get((address, topic, lo, hi))

    def put_logs(self, address, topic, lo, hi, payload):
        self.store[(address, topic, lo, hi)] = payload


class FakeRpc:
    """Serves one log per block, rejecting any window wider than ``cap``."""

    def __init__(self, cap: int, hint: bool = False) -> None:
        self.cap = cap
        self.hint = hint
        self.cache = MemoryCache()
        self.requests: list[tuple[int, int]] = []

    def request(self, method, params, url=None):
        assert method == "eth_getLogs"
        lo = int(params[0]["fromBlock"], 16)
        hi = int(params[0]["toBlock"], 16)
        self.requests.append((lo, hi))
        if hi - lo + 1 > self.cap:
            suffix = f" up to a {self.cap} block range" if self.hint else ""
            raise InvalidRequestError(f"range too wide{suffix}")
        return [{"blockNumber": hex(b), "logIndex": "0x0", "data": "0x"} for b in range(lo, hi + 1)]


def _blocks(logs):
    return [int(log["blockNumber"], 16) for log in logs]


@pytest.mark.parametrize("hint", [False, True])
def test_returns_every_block_exactly_once_under_a_tight_cap(hint):
    rpc = FakeRpc(cap=10, hint=hint)
    logs = fetch_logs(rpc, ADDR, [TOPIC], 1_000, 1_099, chunk=100)
    assert _blocks(logs) == list(range(1_000, 1_100))


def test_learned_cap_is_reused_instead_of_failing_every_window():
    rpc = FakeRpc(cap=10)
    fetch_logs(rpc, ADDR, [TOPIC], 0, 999, chunk=100)
    rejected = [r for r in rpc.requests if r[1] - r[0] + 1 > 10]
    # Halving 100 -> 50 -> 25 -> 12 -> 6 takes four rejections once, not per window.
    assert len(rejected) <= 4


def test_hint_jumps_straight_to_the_cap():
    rpc = FakeRpc(cap=10, hint=True)
    fetch_logs(rpc, ADDR, [TOPIC], 0, 999, chunk=100)
    assert len([r for r in rpc.requests if r[1] - r[0] + 1 > 10]) == 1


def test_second_scan_is_served_from_cache():
    rpc = FakeRpc(cap=10, hint=True)
    first = fetch_logs(rpc, ADDR, [TOPIC], 0, 99, chunk=10)
    made = len(rpc.requests)
    second = fetch_logs(rpc, ADDR, [TOPIC], 0, 99, chunk=10)
    assert second == first
    assert len(rpc.requests) == made


def test_unsatisfiable_single_block_surfaces_the_error():
    rpc = FakeRpc(cap=0)
    with pytest.raises(InvalidRequestError):
        fetch_logs(rpc, ADDR, [TOPIC], 5, 5, chunk=1)
