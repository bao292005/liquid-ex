"""Offline tests for the trace and event decoders (no network)."""

from __future__ import annotations

import pytest
from eth_abi import encode

from liqex.chain.abi import selector
from liqex.chain.rpc import RpcError
from liqex.config.addresses import LIQUIDATION_CALL_V3_TOPIC
from liqex.ingest.tx_trace import (
    InconsistentTracePrices,
    oracle_prices_in_trace,
    reserve_prices_in_trace,
    trace_transaction,
)
from liqex.ingest.v3_liquidations import decode_liquidation_call, liquidations_in_tx

ORACLE = "0x54586bE62E3c3580375aE3723C145253060Ca0C2"
POOL = "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
USER = "0x" + "11" * 20
LIQUIDATOR = "0x" + "22" * 20


def _price_call(asset: str, price: int, **extra) -> dict:
    data = "0x" + selector("getAssetPrice(address)").hex() + asset[2:].rjust(64, "0")
    return {"to": ORACLE, "input": data, "output": hex(price), **extra}


def _reserve_call(reserve_id: int, price: int, **extra) -> dict:
    data = "0x" + selector("getReservePrice(uint256)").hex() + f"{reserve_id:064x}"
    return {"to": ORACLE, "input": data, "output": hex(price), **extra}


class TestOraclePricesInTrace:
    def test_collects_nested_calls_and_lowercases_assets(self):
        trace = {"to": POOL, "calls": [{"to": POOL, "calls": [_price_call(WETH, 3000)]}]}
        trace["calls"].append(_price_call(USDC, 1))
        assert oracle_prices_in_trace(trace, ORACLE) == {WETH: 3000, USDC: 1}

    def test_repeated_identical_reads_are_fine(self):
        trace = {"calls": [_price_call(WETH, 3000), _price_call(WETH, 3000)]}
        assert oracle_prices_in_trace(trace, ORACLE) == {WETH: 3000}

    def test_conflicting_reads_are_a_hard_error(self):
        trace = {"calls": [_price_call(WETH, 3000), _price_call(WETH, 3001)]}
        with pytest.raises(InconsistentTracePrices):
            oracle_prices_in_trace(trace, ORACLE)

    def test_reverted_and_empty_calls_are_skipped(self):
        trace = {
            "calls": [
                _price_call(WETH, 999, error="execution reverted"),
                {**_price_call(USDC, 1), "output": ""},
                _price_call(WETH, 3000),
            ]
        }
        assert oracle_prices_in_trace(trace, ORACLE) == {WETH: 3000}

    def test_other_targets_and_selectors_are_ignored(self):
        other = {**_price_call(WETH, 5), "to": POOL}
        wrong_selector = {"to": ORACLE, "input": "0xdeadbeef", "output": "0x1"}
        assert oracle_prices_in_trace({"calls": [other, wrong_selector]}, ORACLE) == {}

    def test_oracle_match_is_case_insensitive(self):
        trace = {"calls": [{**_price_call(WETH, 7), "to": ORACLE.lower()}]}
        assert oracle_prices_in_trace(trace, ORACLE) == {WETH: 7}


class TestReservePricesInTrace:
    def test_collects_by_reserve_id(self):
        trace = {"calls": [_reserve_call(3, 111), {"calls": [_reserve_call(10, 222)]}]}
        assert reserve_prices_in_trace(trace, ORACLE) == {3: 111, 10: 222}

    def test_conflict_raises_and_revert_skipped(self):
        with pytest.raises(InconsistentTracePrices):
            reserve_prices_in_trace({"calls": [_reserve_call(3, 1), _reserve_call(3, 2)]}, ORACLE)
        assert reserve_prices_in_trace({"calls": [_reserve_call(3, 1, error="x")]}, ORACLE) == {}


def test_trace_requires_fallback_rpc():
    class NoFallback:
        fallback_url = None

    with pytest.raises(RpcError):
        trace_transaction(NoFallback(), "0xabc")  # type: ignore[arg-type]


def _topic(address: str) -> str:
    return "0x" + address[2:].lower().rjust(64, "0")


def _log(*, address: str = POOL, topic0: str = LIQUIDATION_CALL_V3_TOPIC, receive: bool = False):
    data = encode(["uint256", "uint256", "address", "bool"], [123, 456, LIQUIDATOR, receive]).hex()
    return {
        "address": address,
        "topics": [topic0, _topic(WETH), _topic(USDC), _topic(USER)],
        "data": "0x" + data,
        "transactionHash": "0xabc",
        "blockNumber": hex(24_000_000),
        "logIndex": hex(7),
    }


class TestDecodeLiquidationCall:
    def test_fields(self):
        ev = decode_liquidation_call(_log(receive=True))
        assert (ev.debt_to_cover, ev.liquidated_collateral_amount) == (123, 456)
        assert ev.collateral_asset.lower() == WETH and ev.debt_asset.lower() == USDC
        assert ev.user.lower() == USER and ev.liquidator.lower() == LIQUIDATOR
        assert (ev.block, ev.log_index, ev.receive_a_token) == (24_000_000, 7, True)

    def test_rejects_other_events(self):
        with pytest.raises(ValueError):
            decode_liquidation_call(_log(topic0="0x" + "00" * 32))


def test_liquidations_in_tx_filters_by_pool_and_topic():
    class FakeRpc:
        def get_transaction_receipt(self, tx_hash):
            return {
                "logs": [
                    _log(),
                    _log(address="0x" + "99" * 20),  # other contract
                    _log(topic0="0x" + "00" * 32),  # other event
                    {"address": POOL, "topics": [], "data": "0x"},  # anonymous log
                    _log(receive=True),
                ]
            }

    events = liquidations_in_tx(FakeRpc(), "0xabc", POOL)  # type: ignore[arg-type]
    assert [e.receive_a_token for e in events] == [False, True]
