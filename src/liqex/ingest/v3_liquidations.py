"""Decode Aave V3 ``LiquidationCall`` events.

``event LiquidationCall(address indexed collateralAsset, address indexed debtAsset,
address indexed user, uint256 debtToCover, uint256 liquidatedCollateralAmount,
address liquidator, bool receiveAToken)``

Note ``debtToCover`` in the event is the debt actually repaid (post close-factor
capping), not the amount the liquidator asked for.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.chain.abi import to_checksum, topic_to_address
from liqex.chain.logs import decode_nonindexed
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import LIQUIDATION_CALL_V3_TOPIC


@dataclass(frozen=True)
class LiquidationEvent:
    tx_hash: str
    block: int
    log_index: int
    pool: str
    collateral_asset: str
    debt_asset: str
    user: str
    debt_to_cover: int
    liquidated_collateral_amount: int
    liquidator: str
    receive_a_token: bool


def decode_liquidation_call(log: dict) -> LiquidationEvent:
    if log["topics"][0].lower() != LIQUIDATION_CALL_V3_TOPIC.lower():
        raise ValueError("not a V3 LiquidationCall log")
    collateral, debt, user = (to_checksum(topic_to_address(t)) for t in log["topics"][1:4])
    debt_to_cover, collateral_amount, liquidator, receive_a_token = decode_nonindexed(
        ["uint256", "uint256", "address", "bool"], log["data"]
    )
    return LiquidationEvent(
        tx_hash=log["transactionHash"],
        block=int(log["blockNumber"], 16),
        log_index=int(log["logIndex"], 16),
        pool=to_checksum(log["address"]),
        collateral_asset=collateral,
        debt_asset=debt,
        user=user,
        debt_to_cover=debt_to_cover,
        liquidated_collateral_amount=collateral_amount,
        liquidator=to_checksum(liquidator),
        receive_a_token=receive_a_token,
    )


def liquidations_in_tx(rpc: ArchiveRpc, tx_hash: str, pool: str) -> list[LiquidationEvent]:
    """Every ``LiquidationCall`` the given pool emitted in one transaction.

    A single tx can liquidate several users or several reserve pairs, so callers
    select by ``log_index`` / ``user`` rather than assuming exactly one.
    """
    receipt = rpc.get_transaction_receipt(tx_hash)
    return [
        decode_liquidation_call(log)
        for log in receipt["logs"]
        if log["address"].lower() == pool.lower()
        and log["topics"]
        and log["topics"][0].lower() == LIQUIDATION_CALL_V3_TOPIC.lower()
    ]
