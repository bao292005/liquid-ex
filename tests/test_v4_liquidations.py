"""V4 LiquidationCall decoding, built from a synthetic log that follows the real ABI."""

from __future__ import annotations

from eth_abi import encode

from liqex.config.addresses import V4_SPOKES
from liqex.ingest.v4_liquidations import (
    LIQUIDATION_CALL_V4_TOPIC,
    decode_v4_liquidation_call,
    spoke_name,
)

LIQUIDATOR = "0x" + "11" * 20
USER = "0x" + "22" * 20


def _log() -> dict:
    data = encode(
        [
            "address",
            "bool",
            "uint256",
            "uint256",
            "(int256,int256,uint256)",
            "uint256",
            "uint256",
            "uint256",
        ],
        [LIQUIDATOR, True, 1000, 900, (-5, -7, 33), 2000, 1950, 1900],
    )
    return {
        "address": V4_SPOKES[0].spoke,
        "topics": [
            LIQUIDATION_CALL_V4_TOPIC,
            hex(3),
            hex(4),
            "0x" + "00" * 12 + "22" * 20,
        ],
        "data": "0x" + data.hex(),
        "transactionHash": "0xabc",
        "blockNumber": hex(26_000_000),
        "logIndex": hex(7),
    }


def test_topic_is_stable():
    # Guards against accidental edits to the signature (hash of the real ISpoke event).
    assert LIQUIDATION_CALL_V4_TOPIC == (
        "0x2a1f12d996f530f89d8038aa293f9fde81cac44b6dfd6225e3358d09b78a4a37"
    )


def test_decode_all_fields():
    e = decode_v4_liquidation_call(_log())
    assert (e.collateral_reserve_id, e.debt_reserve_id) == (3, 4)
    assert e.user.lower() == USER
    assert e.liquidator.lower() == LIQUIDATOR
    assert e.receive_shares is True
    assert (e.debt_amount_restored, e.drawn_shares_liquidated) == (1000, 900)
    assert (e.premium_shares_delta, e.premium_offset_ray_delta, e.premium_restored_ray) == (
        -5,
        -7,
        33,
    )
    assert (e.collateral_amount_removed, e.collateral_shares_liquidated) == (2000, 1950)
    assert e.collateral_shares_to_liquidator == 1900
    assert (e.block, e.log_index) == (26_000_000, 7)


def test_spoke_name_lookup():
    assert spoke_name(V4_SPOKES[0].spoke.lower()) == V4_SPOKES[0].name
    assert spoke_name("0x" + "99" * 20) == "0x" + "99" * 20
