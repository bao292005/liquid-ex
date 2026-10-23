"""Gate 2: replay each real V4 ``LiquidationCall`` with the Python engine and compare.

State is read at block N-1 with ``block.timestamp`` overridden to the timestamp of N, so
interest accrual and hub share prices match the moment the tx executed. The liquidator's
``debtToCover`` is not in the event: try the unbounded ask first (the target-HF path), and
if that does not reproduce the event, retry with the amount actually restored (the cap path).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V4_SPOKES
from liqex.engine.v4_liquidation import (
    amount_restored,
    calculate_liquidation_amounts,
    premium_delta,
)
from liqex.ingest.tx_trace import reserve_prices_in_trace, trace_transaction
from liqex.ingest.v4_liquidations import V4LiquidationEvent
from liqex.ingest.v4_state import read_replay_state

MAX_UINT = 2**256 - 1


def spoke_oracle(spoke: str) -> str:
    return next(s.oracle for s in V4_SPOKES if s.spoke.lower() == spoke.lower())


FIELDS = (
    "debt_amount_restored",
    "drawn_shares_liquidated",
    "premium_shares_delta",
    "premium_offset_ray_delta",
    "premium_restored_ray",
    "collateral_amount_removed",
    "collateral_shares_liquidated",
    "collateral_shares_to_liquidator",
)


@dataclass
class ReplayResult:
    event: V4LiquidationEvent
    predicted: dict[str, int] = field(default_factory=dict)
    mismatched: list[str] = field(default_factory=list)
    mode: str = ""
    """'target' (debtToCover unbounded), 'capped' (debtToCover = restored), or 'error'."""
    error: str = ""

    @property
    def exact(self) -> bool:
        return not self.error and not self.mismatched


def _predict(
    rpc: ArchiveRpc,
    ev: V4LiquidationEvent,
    ts: int,
    debt_to_cover: int,
    prices: dict[int, int] | None = None,
) -> dict[str, int]:
    st = read_replay_state(rpc, ev, ev.block - 1, debt_to_cover, ts, prices)
    amounts = calculate_liquidation_amounts(st.inputs, st.hub)
    d_shares, d_offset, d_restored = premium_delta(st.inputs, amounts)
    return {
        "debt_amount_restored": amount_restored(amounts, st.inputs.drawn_index),
        "drawn_shares_liquidated": amounts.drawn_shares_to_liquidate,
        "premium_shares_delta": d_shares,
        "premium_offset_ray_delta": d_offset,
        "premium_restored_ray": d_restored,
        "collateral_amount_removed": st.hub.remove_by_shares(
            amounts.collateral_shares_to_liquidate
        ),
        "collateral_shares_liquidated": amounts.collateral_shares_to_liquidate,
        "collateral_shares_to_liquidator": amounts.collateral_shares_to_liquidator,
    }


def _diff(ev: V4LiquidationEvent, pred: dict[str, int]) -> list[str]:
    return [f for f in FIELDS if pred[f] != getattr(ev, f)]


def _trace_prices(rpc: ArchiveRpc, ev: V4LiquidationEvent) -> dict[int, int]:
    oracle = spoke_oracle(ev.spoke)
    return reserve_prices_in_trace(trace_transaction(rpc, ev.tx_hash), oracle)


def replay_event(rpc: ArchiveRpc, ev: V4LiquidationEvent) -> ReplayResult:
    """Pass 1 uses N-1 state with timestamp(N). If that does not reproduce the event (typically a
    same-block oracle update), pass 2 recomputes the account with the prices from the tx trace."""
    ts = ev.timestamp or rpc.get_block_timestamp(ev.block)
    best: ReplayResult | None = None
    prices: dict[int, int] | None = None
    for source in ("state", "trace"):
        if source == "trace":
            try:
                prices = _trace_prices(rpc, ev)
            except Exception as exc:  # noqa: BLE001
                assert best is not None
                best.error = best.error or f"trace: {type(exc).__name__}: {exc}"
                return best
        for mode, ask in (("target", MAX_UINT), ("capped", ev.debt_amount_restored)):
            try:
                pred = _predict(rpc, ev, ts, ask, prices)
            except Exception as exc:  # noqa: BLE001 - every failure is a data point
                cand = ReplayResult(
                    ev, mode="error", error=f"{source}/{mode}: {type(exc).__name__}: {exc}"
                )
            else:
                cand = ReplayResult(
                    ev, predicted=pred, mismatched=_diff(ev, pred), mode=f"{source}/{mode}"
                )
            if cand.exact:
                return cand
            if best is None or (
                not cand.error and (best.error or len(cand.mismatched) < len(best.mismatched))
            ):
                best = cand
    assert best is not None
    return best
