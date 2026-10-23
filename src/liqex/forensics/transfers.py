"""Gate 3: check the waterfall against ERC20 ``Transfer`` logs in the same transaction.

The waterfall is derived from the engine and the ``LiquidationCall`` event. Transfer
logs are an independent record of the same movements, so agreement here does not rely
on any modelling assumption:

* debt: the liquidator pays ``debtToCover`` of the debt asset into the pool (a Transfer
  of the debt asset *from* the liquidator);
* collateral: the aToken sends ``liquidatedCollateralAmount`` of the underlying to the
  liquidator (skipped when ``receiveAToken``, which moves aTokens instead);
* protocol fee: the borrower's aTokens move to the treasury (aToken Transfer *from*
  the borrower with value == fee).

Burn events are deliberately not used: aToken burn values are net of accrued interest
and do not equal the seized amount.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.chain.abi import to_checksum, topic_to_address
from liqex.forensics.attribution import Waterfall
from liqex.ingest.v3_liquidations import LiquidationEvent

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


@dataclass(frozen=True)
class Transfer:
    token: str
    sender: str
    recipient: str
    value: int


@dataclass(frozen=True)
class TransferCheck:
    debt_paid: bool
    collateral_received: bool | None
    """``None`` when the liquidator took aTokens, so no underlying moved."""
    protocol_fee_moved: bool | None
    """``None`` when the reserve charges no protocol fee."""

    @property
    def ok(self) -> bool:
        return all(
            v is not False
            for v in (self.debt_paid, self.collateral_received, self.protocol_fee_moved)
        )


def transfers_in_receipt(receipt: dict) -> list[Transfer]:
    out = []
    for log in receipt["logs"]:
        topics = log["topics"]
        if len(topics) == 3 and topics[0].lower() == TRANSFER_TOPIC:  # ERC20, not ERC721
            out.append(
                Transfer(
                    token=to_checksum(log["address"]),
                    sender=to_checksum(topic_to_address(topics[1])),
                    recipient=to_checksum(topic_to_address(topics[2])),
                    value=int(log["data"], 16),
                )
            )
    return out


def check_against_transfers(
    receipt: dict, event: LiquidationEvent, waterfall: Waterfall, collateral_a_token: str
) -> TransferCheck:
    transfers = transfers_in_receipt(receipt)

    debt_paid = any(
        t.token == event.debt_asset
        and t.sender == event.liquidator
        and t.value == event.debt_to_cover
        for t in transfers
    )
    collateral_received = None
    if not event.receive_a_token:
        collateral_received = any(
            t.token == event.collateral_asset
            and t.recipient == event.liquidator
            and t.value == event.liquidated_collateral_amount
            for t in transfers
        )
    fee_moved = None
    if waterfall.protocol_fee:
        fee_moved = any(
            t.token == to_checksum(collateral_a_token)
            and t.sender == event.user
            and t.value == waterfall.protocol_fee
            for t in transfers
        )
    return TransferCheck(debt_paid, collateral_received, fee_moved)
