"""Rebuild the exact position a V3 liquidation transaction acted on.

User balances come from the end of block ``N-1``; market state (indices, reserve
config) from block ``N``, which is the timestamp interest accrued to; prices are the
ones the pool read *inside* the transaction (a same-block oracle update usually
precedes the liquidation, so neither block's end-of-block price is the right one).
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3Market
from liqex.engine.types import PositionState
from liqex.forensics.attribution import Explanation, explain
from liqex.ingest.tx_trace import oracle_prices_in_tx
from liqex.ingest.v3_liquidations import LiquidationEvent, liquidations_in_tx
from liqex.ingest.v3_position import Registry, read_position, read_reserve_registry


@dataclass(frozen=True)
class Reconstruction:
    event: LiquidationEvent
    pre: PositionState
    tx_prices: dict[str, int]


def pick_event(
    events: list[LiquidationEvent], user: str | None = None, log_index: int | None = None
) -> LiquidationEvent:
    """A tx can hold several liquidations; select one rather than guessing."""
    matches = [
        e
        for e in events
        if (log_index is None or e.log_index == log_index)
        and (user is None or e.user.lower() == user.lower())
    ]
    if not matches:
        raise LookupError("no matching LiquidationCall in this transaction")
    if len(matches) > 1:
        raise LookupError(
            f"{len(matches)} LiquidationCall events match; pass user= or log_index= to choose"
        )
    return matches[0]


def reconstruct(
    rpc: ArchiveRpc,
    market: V3Market,
    tx_hash: str,
    user: str | None = None,
    log_index: int | None = None,
    registry: Registry | None = None,
) -> Reconstruction:
    event = pick_event(liquidations_in_tx(rpc, tx_hash, market.pool), user, log_index)
    registry = registry or read_reserve_registry(rpc, market, event.block - 1)
    prices = oracle_prices_in_tx(rpc, tx_hash, market.oracle)
    pre = read_position(
        rpc,
        market,
        registry,
        event.user,
        state_block=event.block - 1,
        env_block=event.block,
        price_overrides=prices,
    )
    return Reconstruction(event=event, pre=pre, tx_prices=prices)


def explain_tx(
    rpc: ArchiveRpc,
    market: V3Market,
    tx_hash: str,
    user: str | None = None,
    log_index: int | None = None,
) -> tuple[Reconstruction, Explanation]:
    rec = reconstruct(rpc, market, tx_hash, user, log_index)
    return rec, explain(rec.pre, rec.event)
