"""Decode Aave V4 ``ISpoke.LiquidationCall`` events (reference/v4_ISpoke.sol L261-273).

Indexed: ``collateralReserveId``, ``debtReserveId``, ``user``. Data: ``liquidator``,
``receiveShares``, ``debtAmountRestored``, ``drawnSharesLiquidated``,
``premiumDelta (sharesDelta, offsetRayDelta, restoredPremiumRay)``, ``collateralAmountRemoved``,
``collateralSharesLiquidated``, ``collateralSharesToLiquidator``.

Unlike V3 the event carries reserve ids, not asset addresses; resolve them with the spoke's
reserve table (``data/v4_params.json``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from liqex.chain.abi import event_topic, to_checksum, topic_to_address
from liqex.chain.logs import decode_nonindexed
from liqex.config.addresses import V4_LIQUIDATION_CALL_SIG, V4_SPOKES_BY_NAME

LIQUIDATION_CALL_V4_TOPIC = event_topic(V4_LIQUIDATION_CALL_SIG)

_DATA_TYPES = [
    "address",
    "bool",
    "uint256",
    "uint256",
    "(int256,int256,uint256)",
    "uint256",
    "uint256",
    "uint256",
]


@dataclass(frozen=True)
class V4LiquidationEvent:
    tx_hash: str
    block: int
    log_index: int
    spoke: str
    collateral_reserve_id: int
    debt_reserve_id: int
    user: str
    liquidator: str
    receive_shares: bool
    debt_amount_restored: int
    drawn_shares_liquidated: int
    premium_shares_delta: int
    premium_offset_ray_delta: int
    premium_restored_ray: int
    collateral_amount_removed: int
    collateral_shares_liquidated: int
    collateral_shares_to_liquidator: int
    timestamp: int = 0
    """Block timestamp (0 if the node omitted ``blockTimestamp``)."""


def decode_v4_liquidation_call(log: dict) -> V4LiquidationEvent:
    if log["topics"][0].lower() != LIQUIDATION_CALL_V4_TOPIC.lower():
        raise ValueError("not a V4 LiquidationCall log")
    collateral_id = int(log["topics"][1], 16)
    debt_id = int(log["topics"][2], 16)
    user = to_checksum(topic_to_address(log["topics"][3]))
    (
        liquidator,
        receive_shares,
        debt_restored,
        drawn_shares,
        (shares_delta, offset_delta, restored_premium),
        collateral_removed,
        shares_liquidated,
        shares_to_liquidator,
    ) = decode_nonindexed(_DATA_TYPES, log["data"])
    return V4LiquidationEvent(
        tx_hash=log["transactionHash"],
        block=int(log["blockNumber"], 16),
        log_index=int(log["logIndex"], 16),
        spoke=to_checksum(log["address"]),
        collateral_reserve_id=collateral_id,
        debt_reserve_id=debt_id,
        user=user,
        liquidator=to_checksum(liquidator),
        receive_shares=receive_shares,
        debt_amount_restored=debt_restored,
        drawn_shares_liquidated=drawn_shares,
        premium_shares_delta=shares_delta,
        premium_offset_ray_delta=offset_delta,
        premium_restored_ray=restored_premium,
        collateral_amount_removed=collateral_removed,
        collateral_shares_liquidated=shares_liquidated,
        collateral_shares_to_liquidator=shares_to_liquidator,
        timestamp=int(log.get("blockTimestamp", "0x0"), 16),
    )


def load_v4_liquidations(path: Path) -> list[V4LiquidationEvent]:
    """Decode a JSONL file of raw logs written by ``scripts/scan_v4_liquidations.py``."""
    with path.open() as fh:
        return [decode_v4_liquidation_call(json.loads(line)) for line in fh if line.strip()]


def spoke_name(address: str) -> str:
    """Human label for a spoke address, falling back to the address itself."""
    for name, spoke in V4_SPOKES_BY_NAME.items():
        if spoke.spoke.lower() == address.lower():
            return name
    return address
