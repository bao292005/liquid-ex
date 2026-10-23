"""JSON-ready views of the engine for the React UI.

No HTTP in this module. Builders that only need engine objects (``*_view``) are pure and are
tested offline; the functions that read the chain use the shared :func:`get_rpc` client, which
tests replace. Every public function validates its input and raises :class:`ApiError`, so the
HTTP layer only has to translate errors.

Conventions: money is USD as a float (display only, the engine stays in integers), a health factor
is a float or ``None`` when the wallet has no debt, amounts are in the asset's own units.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os
import re
import threading
from collections.abc import Callable
from functools import cache, lru_cache, wraps
from pathlib import Path
from typing import Any

from liqex.api import evidence
from liqex.chain.abi import to_checksum
from liqex.chain.rpc import ArchiveRpc, RevertError, RpcError, TxNotFoundError
from liqex.config.addresses import V3_CORE, V4_SPOKES_BY_NAME
from liqex.engine import v3_rules as v3
from liqex.engine.math import RAY, WAD
from liqex.engine.survival import repay_needed, top_up_needed
from liqex.engine.types import PositionState
from liqex.engine.v4_account import (
    NEUTRAL_BPS,
    V4Position,
    account,
    default_pair,
    fall_to_liquidation,
    repay_for_target,
    rise_to_liquidation,
    shocked,
    simulate_liquidation,
    top_up_for_target,
)
from liqex.engine.v4_liquidation import to_value
from liqex.forensics.attribution import Explanation, explain
from liqex.forensics.capo import check_position, oracle_price
from liqex.forensics.reconstruct import reconstruct
from liqex.forensics.timeline import blocks_below_one, hf_timeline
from liqex.forensics.transfers import check_against_transfers, transfers_in_receipt
from liqex.forensics.v4_what_if import actual_v3_outcome, load_spoke_configs, what_if_v4
from liqex.ingest.v3_liquidations import LiquidationEvent, liquidations_in_tx
from liqex.ingest.v3_position import (
    read_account_data,
    read_erc20_metadata,
    read_position,
    read_reserve_registry,
)
from liqex.ingest.v4_position import read_v4_position, read_v4_wallet
from liqex.ingest.wallet import PRESET_WINDOWS, Window, find_liquidations, recent_window

log = logging.getLogger("liqex.api")

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
V4_PARAMS = DATA / "v4_params.json"

USD8 = 1e8
USD26 = 1e26
MAX_RECENT_DAYS = 7
MAX_EVENTS = 200
MOVE_RANGE_PCT = (-95.0, 500.0)
TARGET_HF_RANGE = (1.0, 3.0)

_TX = re.compile(r"^0x[0-9a-fA-F]{64}$")
_ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")


class ApiError(Exception):
    """A failure with a stable machine code and a message that is safe to show to the user."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# --------------------------------------------------------------------------
# Plumbing: shared RPC client, request limiter, input checks, JSON cleaning
# --------------------------------------------------------------------------

_rpc: ArchiveRpc | None = None
_rpc_lock = threading.Lock()
_slots = threading.BoundedSemaphore(int(os.environ.get("LIQEX_API_CONCURRENCY", "6")))
"""Free RPC tiers throttle quickly; at most this many requests touch the chain at once."""


def get_rpc() -> ArchiveRpc:
    global _rpc
    with _rpc_lock:
        if _rpc is None:
            try:
                _rpc = ArchiveRpc()
            except RpcError as exc:
                raise ApiError(
                    503, "rpc_not_configured", "Máy chủ chưa được cấu hình RPC (ALCHEMY_RPC_URL)."
                ) from exc
        return _rpc


def limited(fn: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        with _slots:
            return fn(*args, **kwargs)

    return run


def clean(value: Any) -> Any:
    """Replace NaN/Infinity (illegal in JSON) with ``None``, recursively."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    return value


def require_tx(text: str) -> str:
    if not _TX.match(text.strip()):
        raise ApiError(422, "bad_tx", "Mã giao dịch không hợp lệ: cần 0x và 64 ký tự hex.")
    return text.strip().lower()


def require_address(text: str) -> str:
    if not _ADDR.match(text.strip()):
        raise ApiError(
            422, "bad_address", "Địa chỉ ví không hợp lệ: cần 0x và 40 ký tự hex (chưa hỗ trợ ENS)."
        )
    return to_checksum(text.strip())


def hf_float(hf: int) -> float | None:
    """Health factor as a float, ``None`` for "no debt" (the contract returns uint256.max)."""
    return None if hf >= 2**128 else hf / 1e18


def iso(timestamp: int) -> str:
    return dt.datetime.fromtimestamp(timestamp, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def usd8(value: int) -> float:
    return value / USD8


def usd26(value: int) -> float:
    return value / USD26


# --------------------------------------------------------------------------
# Windows
# --------------------------------------------------------------------------

_BY_LABEL = {w.label: w for w in PRESET_WINDOWS}
WINDOWS: tuple[tuple[str, str, Window], ...] = (
    ("jan2026", "Biến động 01–02/2026", _BY_LABEL["2026-01/02 cascade"]),
    ("oct2025", "Biến động 10/2025", _BY_LABEL["2025-10 cascade"]),
    ("dec2025", "Yên tĩnh 12/2025", _BY_LABEL["2025-12 quiet period"]),
    ("mar2026", "Sự cố oracle 03/2026", _BY_LABEL["2026-03 wstETH oracle incident"]),
)


WINDOW_TIMES = {
    "oct2025": (1759968011, 1760227199),
    "dec2025": (1764547211, 1765065599),
    "jan2026": (1769817611, 1770336011),
    "mar2026": (1773140399, 1773158435),
}
"""Unix time of each window's first and last block. Block times never change, so they are fixed."""

COHORT_FILES = {
    "oct2025": "cohort_cascade_oct2025_final.jsonl",
    "dec2025": "cohort_control_dec2025_final.jsonl",
    "jan2026": "cohort_cascade_jan2026_final.jsonl",
}


@cache
def cohort_totals(window_id: str) -> dict | None:
    """Cases and debt repaid in a window, from the cohort study. ``None`` if it was not run.

    Counts exclude errors and wallets liquidated more than once in a block, the same rule the
    study uses everywhere, so the numbers match the study's tables.
    """
    name = COHORT_FILES.get(window_id)
    path = DATA / name if name else None
    if path is None or not path.exists():
        return None
    cases, repaid = 0, 0
    with path.open() as fh:
        for line in fh:
            row = json.loads(line)
            if "error" in row or row.get("repeat_in_block"):
                continue
            cases += 1
            repaid += row["v3_debt_repaid_base"]
    return {"cases": cases, "repaid_usd": repaid / USD8}


def window_view(window_id: str, label: str, w: Window) -> dict:
    start, end = WINDOW_TIMES[window_id]
    return {
        "id": window_id,
        "label": label,
        "from_block": w.from_block,
        "to_block": w.to_block,
        "blocks": w.blocks,
        "start": iso(start),
        "end": iso(end),
        "study": cohort_totals(window_id),
    }


def meta() -> dict:
    return {
        "windows": [window_view(i, label, w) for i, label, w in WINDOWS],
        "recent_days_max": MAX_RECENT_DAYS,
        "spokes": list(V4_SPOKES_BY_NAME),
        "market": "Aave V3 Core · Ethereum",
    }


def resolve_window(rpc: ArchiveRpc, window_id: str, days: int | None) -> tuple[str, Window]:
    if window_id == "recent":
        if days is None or not 1 <= days <= MAX_RECENT_DAYS:
            raise ApiError(422, "bad_days", f"Số ngày phải từ 1 đến {MAX_RECENT_DAYS}.")
        w = recent_window(rpc.block_number(), days)
        return f"{days} ngày gần nhất", w
    for wid, label, w in WINDOWS:
        if wid == window_id:
            return label, w
    raise ApiError(422, "bad_window", "Cửa sổ tìm kiếm không hợp lệ.")


# --------------------------------------------------------------------------
# V3: lists of liquidations
# --------------------------------------------------------------------------


def event_row(rpc: ArchiveRpc, ev: LiquidationEvent, timestamps: dict[int, int]) -> dict:
    c_sym, c_dec = read_erc20_metadata(rpc, ev.collateral_asset, ev.block - 1)
    d_sym, d_dec = read_erc20_metadata(rpc, ev.debt_asset, ev.block - 1)
    if ev.block not in timestamps:
        timestamps[ev.block] = rpc.get_block_timestamp(ev.block)
    return {
        "tx": ev.tx_hash,
        "log_index": ev.log_index,
        "block": ev.block,
        "time": iso(timestamps[ev.block]),
        "user": ev.user,
        "liquidator": ev.liquidator,
        "collateral": {"symbol": c_sym, "amount": ev.liquidated_collateral_amount / 10**c_dec},
        "debt": {"symbol": d_sym, "amount": ev.debt_to_cover / 10**d_dec},
        "receive_a_token": ev.receive_a_token,
    }


@limited
def wallet_liquidations(address: str, window_id: str, days: int | None = None) -> dict:
    addr = require_address(address)
    rpc = get_rpc()
    label, window = resolve_window(rpc, window_id, days)
    events = find_liquidations(rpc, V3_CORE, addr, window)
    timestamps: dict[int, int] = {}
    shown = events[:MAX_EVENTS]
    return clean(
        {
            "address": addr,
            "window": {
                "id": window_id,
                "label": label,
                "from_block": window.from_block,
                "to_block": window.to_block,
                "blocks": window.blocks,
            },
            "total": len(events),
            "truncated": len(events) > MAX_EVENTS,
            "events": [event_row(rpc, ev, timestamps) for ev in shown],
        }
    )


@limited
def tx_events(tx: str) -> dict:
    tx_hash = require_tx(tx)
    rpc = get_rpc()
    events = liquidations_of(rpc, tx_hash)
    timestamps: dict[int, int] = {}
    return clean({"tx": tx_hash, "events": [event_row(rpc, ev, timestamps) for ev in events]})


# --------------------------------------------------------------------------
# V3: one liquidation
# --------------------------------------------------------------------------


def liquidations_of(rpc: ArchiveRpc, tx: str) -> list[LiquidationEvent]:
    """The pool's liquidations inside one transaction; a missing transaction is a 404."""
    try:
        events = liquidations_in_tx(rpc, tx, V3_CORE.pool)
    except TxNotFoundError as exc:
        raise ApiError(
            404, "tx_not_found", "Không tìm thấy giao dịch này trên Ethereum mainnet."
        ) from exc
    if not events:
        raise ApiError(
            404, "no_liquidation", "Giao dịch này không có vụ thanh lý nào của Aave V3 Core."
        )
    return events


def select_event(
    events: list[LiquidationEvent], user: str | None, log_index: int | None
) -> LiquidationEvent:
    """The one liquidation the caller means. Several matches is a 409, none is a 404."""
    matches = [
        e
        for e in events
        if (log_index is None or e.log_index == log_index)
        and (user is None or e.user.lower() == user.lower())
    ]
    if not matches:
        raise ApiError(404, "no_match", "Không có vụ thanh lý khớp với ví hoặc vị trí đã chọn.")
    if len(matches) > 1:
        raise ApiError(409, "ambiguous", "Giao dịch có nhiều vụ thanh lý: hãy chọn một vụ cụ thể.")
    return matches[0]


@lru_cache(maxsize=64)
def _load_case(tx: str, user: str | None, log_index: int | None):
    rpc = get_rpc()
    events = liquidations_of(rpc, tx)
    event = select_event(events, user, log_index)
    registry = read_reserve_registry(rpc, V3_CORE, event.block - 1)
    rec = reconstruct(
        rpc, V3_CORE, tx, user=event.user, log_index=event.log_index, registry=registry
    )
    return event, rec.pre, explain(rec.pre, rec.event), registry


def _case_args(
    tx: str, user: str | None, log_index: int | None
) -> tuple[str, str | None, int | None]:
    return (
        require_tx(tx),
        require_address(user) if user else None,
        log_index if log_index is None or log_index >= 0 else None,
    )


def summary_view(ex: Explanation, oracle_wrongful: bool) -> dict:
    w, x = ex.waterfall, ex.excess
    return {
        "hf_before": hf_float(ex.health_factor_before),
        "debt_repaid_usd": usd8(w.collateral_seized_base - w.bonus_base),
        "seized_usd": usd8(w.collateral_seized_base),
        "bonus_usd": usd8(w.bonus_base),
        "excess_bonus_usd": usd8(x.excess_bonus_base),
        "reachable": x.minimum.reachable,
        "over_ratio": x.over_liquidation_ratio if x.minimum.reachable else None,
        "oracle_wrongful": oracle_wrongful,
    }


@lru_cache(maxsize=256)
def _summary(tx: str, user: str | None, log_index: int | None) -> dict:
    _event, pre, ex, _reg = _load_case(tx, user, log_index)
    reports = check_position(get_rpc(), V3_CORE, pre)
    wrongful = any(r.wrongful for r in reports if r.check.anomalous)
    return clean(summary_view(ex, wrongful))


@limited
def liquidation_summary(tx: str, user: str | None, log_index: int | None) -> dict:
    return _summary(*_case_args(tx, user, log_index))


def rescue_views(pre: PositionState) -> list[dict]:
    out = []
    for kind, reserves, solve in (
        ("top_up", pre.collaterals, top_up_needed),
        ("repay", pre.debts, repay_needed),
    ):
        for reserve in reserves:
            r = solve(pre, reserve.asset)
            out.append(
                {
                    "kind": kind,
                    "symbol": r.symbol,
                    "reachable": r.reachable,
                    "amount": r.amount / reserve.asset_unit,
                    "amount_usd": usd8(r.amount_base),
                    "hf_after": hf_float(r.hf_after),
                    "note": r.note,
                }
            )
    return sorted(out, key=lambda r: (not r["reachable"], r["amount_usd"]))


def capo_views(reports: list) -> list[dict]:
    return [
        {
            "symbol": r.check.symbol,
            "role": r.role,
            "anomalous": r.check.anomalous,
            "wrongful": r.wrongful,
            "deviation_pct": r.check.deviation_bps / 100,
            "oracle_ratio": r.check.oracle_ratio / 1e18,
            "true_ratio": r.check.true_ratio / 1e18,
            "hf_as_priced": hf_float(r.hf_as_priced),
            "hf_corrected": hf_float(r.hf_corrected),
        }
        for r in reports
    ]


def case_view(
    event: LiquidationEvent,
    pre: PositionState,
    ex: Explanation,
    chain_hf: int,
    timestamp: int,
    capo: list[dict],
    verification: dict,
) -> dict:
    w, x = ex.waterfall, ex.excess
    coll, debt = pre.reserve(event.collateral_asset), pre.reserve(event.debt_asset)
    acct = v3.calculate_account_data(pre)
    return {
        "tx": event.tx_hash,
        "log_index": event.log_index,
        "block": event.block,
        "time": iso(timestamp),
        "user": event.user,
        "liquidator": event.liquidator,
        "collateral": {
            "symbol": coll.symbol,
            "amount": event.liquidated_collateral_amount / coll.asset_unit,
            "seized_amount": w.collateral_seized / coll.asset_unit,
        },
        "debt": {"symbol": debt.symbol, "amount": w.debt_repaid / debt.asset_unit},
        "position": {
            "collateral_usd": usd8(acct.total_collateral_base),
            "debt_usd": usd8(acct.total_debt_base),
        },
        "hf": {
            "previous_block": hf_float(chain_hf),
            "at_tx": hf_float(ex.health_factor_before),
            "after_actual": hf_float(x.actual_hf_after),
            "after_minimum": hf_float(x.minimum_hf_after) if x.minimum.reachable else None,
        },
        "oracle_moved_in_block": ex.health_factor_before < WAD <= chain_hf,
        "waterfall": {
            "debt_repaid_usd": usd8(w.collateral_seized_base - w.bonus_base),
            "seized_usd": usd8(w.collateral_seized_base),
            "bonus_usd": usd8(w.bonus_base),
            "protocol_fee_usd": usd8(w.protocol_fee_base),
            "liquidator_bonus_usd": usd8(w.liquidator_bonus_base),
        },
        "excess": {
            "reachable": x.minimum.reachable,
            "minimum_debt": x.minimum.debt_to_cover / debt.asset_unit,
            "actual_debt": w.debt_repaid / debt.asset_unit,
            "ratio": x.over_liquidation_ratio if x.minimum.reachable else None,
            "excess_collateral_usd": usd8(x.excess_collateral_base),
            "excess_bonus_usd": usd8(x.excess_bonus_base),
        },
        "capo": capo,
        "rescue": rescue_views(pre),
        "verification": verification,
    }


@lru_cache(maxsize=64)
def _case(tx: str, user: str | None, log_index: int | None) -> dict:
    event, pre, ex, registry = _load_case(tx, user, log_index)
    rpc = get_rpc()
    chain_hf = read_account_data(rpc, V3_CORE, event.user, event.block - 1).health_factor
    capo = capo_views(check_position(rpc, V3_CORE, pre))
    verification: dict
    try:
        a_token = next(r.a_token for r in registry.values() if r.asset == event.collateral_asset)
        check = check_against_transfers(
            rpc.get_transaction_receipt(tx), event, ex.waterfall, a_token
        )
        verification = {
            "available": True,
            "engine_matches_event": ex.waterfall.engine_matches_event,
            "debt_paid": check.debt_paid,
            "collateral_received": check.collateral_received,
            "protocol_fee_moved": check.protocol_fee_moved,
            "ok": check.ok,
        }
    except RpcError:
        log.exception("transfer check failed for %s", tx)
        verification = {"available": False}
    return clean(
        case_view(
            event, pre, ex, chain_hf, rpc.get_block_timestamp(event.block), capo, verification
        )
    )


@limited
def case_detail(tx: str, user: str | None, log_index: int | None) -> dict:
    return _case(*_case_args(tx, user, log_index))


@limited
def case_timeline(user: str, block: int) -> dict:
    addr = require_address(user)
    if block < 2:
        raise ApiError(422, "bad_block", "Số block không hợp lệ.")
    points = [
        p for p in hf_timeline(get_rpc(), V3_CORE, addr, block) if p.health_factor is not None
    ]
    return clean(
        {
            "step_blocks": 5,
            "points": [
                {"blocks_before": p.blocks_before, "hf": hf_float(p.health_factor)} for p in points
            ],
            "below_one_blocks": blocks_below_one(points),
        }
    )


def v4_what_if_views(
    rows: list,
    pre: PositionState | None = None,
    hf_after_v3: int | None = None,
    configs: list | None = None,
) -> list[dict]:
    """One row per V4 spoke with several measures side by side, and no single verdict.

    V4 repays more debt per call than V3, so absolute loss alone favours whichever repays less.
    Rates (bonus / debt repaid), the debt repaid and the health factor afterwards each tell part
    of the story and can point in different directions; the UI shows them next to each other.
    """
    out = []
    targets = {c.label: c.target_health_factor for c in (configs or [])}
    for row in rows:
        if row.result is None:
            out.append({"spoke": row.spoke, "skipped": row.skipped})
            continue
        r = row.result
        hf_v4 = None
        if pre is not None:
            after = v3.calculate_account_data(v3.apply_liquidation(pre, r.v4_outcome))
            hf_v4 = hf_float(after.health_factor)
        debt_v3, debt_v4 = usd8(r.v3_debt_repaid_base), usd8(r.v4_debt_repaid_base)
        loss_v3, loss_v4 = usd8(r.borrower_loss_v3_base), usd8(r.borrower_loss_v4_base)
        out.append(
            {
                "spoke": row.spoke,
                "skipped": None,
                "loss_v3_usd": loss_v3,
                "loss_v4_usd": loss_v4,
                "debt_v3_usd": debt_v3,
                "debt_v4_usd": debt_v4,
                "seized_v3_usd": usd8(r.v3_collateral_seized_base),
                "seized_v4_usd": usd8(r.v4_collateral_seized_base),
                "bonus_v4_pct": (r.v4_bonus_bps - 10_000) / 100,
                "bonus_v3_pct": (r.v3_bonus_bps - 10_000) / 100,
                "rate_v3_pct": 100 * loss_v3 / debt_v3 if debt_v3 else None,
                "rate_v4_pct": 100 * loss_v4 / debt_v4 if debt_v4 else None,
                "debt_ratio": debt_v4 / debt_v3 if debt_v3 else None,
                "hf_after_v3": None if hf_after_v3 is None else hf_float(hf_after_v3),
                "hf_after_v4": hf_v4,
                "target_hf": None if row.spoke not in targets else targets[row.spoke] / 1e18,
                "v4_worse": r.v4_is_worse,
            }
        )
    return out


WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"


def _price_or_none(rpc: ArchiveRpc, asset: str, block: int) -> int | None:
    try:
        return oracle_price(rpc, V3_CORE, asset, block)
    except RevertError:  # the oracle had no price for this asset at that block
        return None


@lru_cache(maxsize=64)
def _evidence(tx: str, user: str | None, log_index: int | None) -> dict:
    event, pre, ex, registry = _load_case(tx, user, log_index)
    rpc = get_rpc()
    prev = event.block - 1
    prices_prev = {r.asset.lower(): _price_or_none(rpc, r.asset, prev) for r in pre.reserves}
    chain_hf = read_account_data(rpc, V3_CORE, event.user, prev).health_factor
    engine_hf, reason = None, ""
    try:
        # The very check Gate 1 ran: our maths at the end of block N-1, with that block's own prices.
        engine_hf = v3.calculate_account_data(
            read_position(rpc, V3_CORE, registry, event.user, state_block=prev)
        ).health_factor
    except NotImplementedError as exc:
        reason = str(exc)
    receipt = rpc.get_transaction_receipt(tx)
    gas_used = int(receipt["gasUsed"], 16) if receipt.get("gasUsed") else None
    gas_price = int(receipt["effectiveGasPrice"], 16) if receipt.get("effectiveGasPrice") else None
    return clean(
        evidence.build_evidence(
            event=event,
            pre=pre,
            ex=ex,
            registry=registry,
            prices_prev=prices_prev,
            chain_hf=chain_hf,
            engine_hf_prev=engine_hf,
            selfcheck_reason=reason,
            transfers=transfers_in_receipt(receipt),
            gas_used=gas_used,
            gas_price=gas_price,
            eth_price_raw=_price_or_none(rpc, WETH, event.block),
            events_in_tx=len(liquidations_of(rpc, tx)),
            pool=V3_CORE.pool,
            oracle=V3_CORE.oracle,
            data_provider=V3_CORE.protocol_data_provider,
        )
    )


@limited
def case_evidence(tx: str, user: str | None, log_index: int | None) -> dict:
    return _evidence(*_case_args(tx, user, log_index))


@lru_cache(maxsize=64)
def _case_v4(tx: str, user: str | None, log_index: int | None) -> dict:
    event, pre, ex, _reg = _load_case(tx, user, log_index)
    coll = pre.reserve(event.collateral_asset)
    try:
        configs = load_spoke_configs(coll.symbol, V4_PARAMS)
    except FileNotFoundError:
        configs = []
    v3_actual = actual_v3_outcome(event, ex.waterfall.protocol_fee, coll.liquidation_bonus)
    rows = what_if_v4(pre, event, v3_actual, configs)
    views = v4_what_if_views(rows, pre, ex.excess.actual_hf_after, configs)
    return clean({"collateral": coll.symbol, "spokes": views})


@limited
def case_v4(tx: str, user: str | None, log_index: int | None) -> dict:
    return _case_v4(*_case_args(tx, user, log_index))


# --------------------------------------------------------------------------
# V4: live wallet and scenarios
# --------------------------------------------------------------------------


def is_verified(pos: V4Position) -> bool:
    """The maths here equals what the spoke itself reports for this wallet and block."""
    if pos.chain is None:
        return False
    local = account(pos)
    return (
        local.health_factor == pos.chain.health_factor
        and local.debt_value_ray == pos.chain.debt_value_ray
        and local.collateral_value == pos.chain.collateral_value
    )


def has_premium(pos: V4Position) -> bool:
    return pos.risk_premium > 0 or any(h.premium_shares > 0 for h in pos.holdings)


def funded_rows(pos: V4Position) -> list[dict]:
    """Holdings that carry a balance; a reserve can be switched on as collateral and be empty."""
    rows = []
    for h in pos.holdings:
        if h.is_collateral and h.collateral_assets > 0:
            rows.append(
                {
                    "reserve_id": h.reserve_id,
                    "symbol": h.symbol,
                    "role": "collateral",
                    "amount": h.collateral_assets / h.unit,
                    "usd": usd26(to_value(h.collateral_assets, h.decimals, h.price)),
                    "price_usd": h.price / USD8,
                    "collateral_factor": h.collateral_factor / 100,
                }
            )
        if h.is_borrowing and h.debt_ray() > 0:
            debt_units = -(-h.debt_ray() // RAY)
            rows.append(
                {
                    "reserve_id": h.reserve_id,
                    "symbol": h.symbol,
                    "role": "debt",
                    "amount": debt_units / h.unit,
                    "usd": usd26(to_value(debt_units, h.decimals, h.price)),
                    "price_usd": h.price / USD8,
                    "collateral_factor": None,
                }
            )
    return rows


def position_view(pos: V4Position) -> dict:
    acct = account(pos)
    fall = fall_to_liquidation(pos)
    rises = []
    for h in pos.debts:
        d = rise_to_liquidation(pos, {h.reserve_id})
        if d.status == "safe" and d.change_pct is not None and d.change_pct <= 200:
            rises.append({"symbol": h.symbol, "change_pct": d.change_pct})
    return {
        "spoke": pos.spoke,
        "block": pos.block,
        "verified": is_verified(pos),
        "has_premium": has_premium(pos),
        "hf": hf_float(acct.health_factor),
        "has_debt": acct.has_debt,
        "collateral_usd": usd26(acct.collateral_value),
        "debt_usd": usd26(acct.debt_value_ray // RAY),
        "target_hf": hf_float(pos.target_health_factor),
        "holdings": funded_rows(pos),
        "fall": {"status": fall.status, "change_pct": fall.change_pct},
        "rises": rises,
        "evidence": None
        if pos.spoke not in V4_SPOKES_BY_NAME
        else evidence.v4_position_evidence(
            pos, V4_SPOKES_BY_NAME[pos.spoke].spoke, V4_SPOKES_BY_NAME[pos.spoke].oracle
        ),
    }


@limited
def v4_wallet(address: str) -> dict:
    addr = require_address(address)
    rpc = get_rpc()
    head = rpc.block_number()
    positions = read_v4_wallet(rpc, addr, head)
    return clean(
        {"address": addr, "block": head, "positions": [position_view(p) for p in positions]}
    )


@lru_cache(maxsize=64)
def _read_position(address: str, spoke: str, block: int) -> V4Position:
    pos = read_v4_position(get_rpc(), V4_SPOKES_BY_NAME[spoke], address, block)
    if pos is None:
        raise ApiError(404, "no_position", "Ví không có vị thế ở thị trường con này.")
    return pos


def liquidation_result_view(pos: V4Position, liq) -> dict:
    c, d = pos.holding(liq.collateral_reserve_id), pos.holding(liq.debt_reserve_id)
    return {
        "collateral_symbol": liq.collateral_symbol,
        "debt_symbol": liq.debt_symbol,
        "debt_repaid": liq.debt_repaid / d.unit,
        "collateral_removed": liq.collateral_removed / c.unit,
        "collateral_usd": usd26(liq.collateral_value),
        "bonus_pct": liq.realised_bonus_rate * 100,
        "hf_after": None if liq.health_factor_after is None else hf_float(liq.health_factor_after),
        "fully_closed": liq.fully_closed,
        "bad_debt": liq.bad_debt,
        "unpaid_usd": usd26(liq.unpaid_value),
    }


def simulate_view(pos: V4Position, moves_pct: dict[int, float], target_hf: float) -> dict:
    """Apply price moves (percent per reserve) and report HF, liquidation and the least rescue."""
    funded = {r["reserve_id"] for r in funded_rows(pos)}
    unknown = sorted(set(moves_pct) - funded)
    if unknown:
        raise ApiError(422, "bad_reserve", f"Tài sản {unknown} không có số dư trong vị thế này.")
    lo, hi = MOVE_RANGE_PCT
    multipliers = {
        rid: NEUTRAL_BPS + round(max(lo, min(hi, pct)) * 100) for rid, pct in moves_pct.items()
    }
    if not TARGET_HF_RANGE[0] <= target_hf <= TARGET_HF_RANGE[1]:
        raise ApiError(422, "bad_target", "HF mục tiêu phải từ 1.0 đến 3.0.")
    target = round(target_hf * 100) * 10**16

    scenario = shocked(pos, multipliers)
    now, after = account(pos), account(scenario)
    out: dict[str, Any] = {
        "hf_now": hf_float(now.health_factor),
        "hf_scenario": hf_float(after.health_factor),
        "liquidatable": after.has_debt and after.health_factor < WAD,
        "liquidation": None,
        "rescue": [],
    }
    if out["liquidatable"]:
        pair = default_pair(scenario)
        if pair is not None:
            try:
                liq = simulate_liquidation(scenario, *pair)
                if liq is not None:
                    out["liquidation"] = liquidation_result_view(scenario, liq)
            except Exception as exc:
                log.exception("liquidation simulation failed")
                out["liquidation"] = {"error": str(exc)}
    if after.has_debt and after.health_factor < target:
        for h in scenario.collaterals:
            if h.collateral_factor > 0 and h.collateral_assets > 0:
                r = top_up_for_target(scenario, h.reserve_id, target)
                out["rescue"].append(_rescue_view("top_up", h, r))
        for h in scenario.debts:
            if h.debt_ray() > 0:
                out["rescue"].append(
                    _rescue_view("repay", h, repay_for_target(scenario, h.reserve_id, target))
                )
        out["rescue"].sort(key=lambda r: (not r["reachable"], r["amount_usd"]))
    return out


def _rescue_view(kind: str, h, r) -> dict:
    return {
        "kind": kind,
        "symbol": h.symbol,
        "reachable": r.reachable,
        "amount": r.amount / h.unit,
        "amount_usd": usd26(r.amount_value),
        "hf_after": hf_float(r.hf_after),
        "note": r.note,
    }


@limited
def v4_simulate(
    address: str, spoke: str, block: int, moves_pct: dict[int, float], target_hf: float
) -> dict:
    addr = require_address(address)
    if spoke not in V4_SPOKES_BY_NAME:
        raise ApiError(422, "bad_spoke", "Thị trường con (spoke) không hợp lệ.")
    if block < 2:
        raise ApiError(422, "bad_block", "Số block không hợp lệ.")
    pos = _read_position(addr, spoke, block)
    if not is_verified(pos):
        raise ApiError(
            409,
            "unverified",
            "Số tính ở đây lệch với số hợp đồng báo cho ví này, nên không mô phỏng.",
        )
    return clean(simulate_view(pos, moves_pct, target_hf))
