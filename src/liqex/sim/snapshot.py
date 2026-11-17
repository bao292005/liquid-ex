"""Snapshot vị thế Aave V3 thật cho mô phỏng (prereg §2): lưu ra JSON, dựng lại offline.

File snapshot: ``{"meta": {...}, "users": {address_lower: record}}``. Mỗi ``record`` có ``status``:

* ``ok``              - có vị thế, có nợ, tỷ lệ giá trị thiếu giá <= ngưỡng: dùng được.
* ``no_position``     - bitmap user trống ở block snapshot (loại, đếm).
* ``no_debt``         - có tài sản nhưng không có nợ (không thể bị thanh lý).
* ``excluded_price``  - tỷ lệ giá trị tài sản không có trong price_paths > ngưỡng (prereg §2: 5%).
* ``error``           - đọc chain lỗi (vd. eMode có price source tuỳ biến).

Số nguyên lớn lưu dạng số JSON thường (Python json giữ chính xác); đừng đọc bằng JS.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from liqex.engine import v3_rules as v3
from liqex.engine.types import EModeCategory, PositionState, ReserveState

MISSING_PRICE_LIMIT = 0.05  # prereg §2
STATUSES = ("ok", "no_position", "no_debt", "excluded_price", "error")


def position_to_dict(pos: PositionState) -> dict:
    return {
        "user": pos.user,
        "block": pos.block,
        "market": pos.market,
        "timestamp": pos.timestamp,
        "emode": asdict(pos.emode),
        "reserves": [asdict(r) for r in pos.reserves],
    }


def position_from_dict(d: dict) -> PositionState:
    return PositionState(
        user=d["user"],
        block=d["block"],
        market=d["market"],
        reserves=tuple(ReserveState(**r) for r in d["reserves"]),
        emode=EModeCategory(**d["emode"]),
        timestamp=d["timestamp"],
    )


def missing_price_fraction(pos: PositionState, priced_assets: set[str]) -> tuple[float, list[str]]:
    """Share of the position's value (collateral counted by the pool + debt, USD at snapshot
    prices) held in assets absent from ``priced_assets`` (lower-case addresses), and those assets."""
    total = missing = 0.0
    gone: list[str] = []
    for r in pos.reserves:
        value = 0.0
        if r.used_as_collateral:
            value += v3.a_token_balance(r) / r.asset_unit * r.price / 1e8
        if r.is_borrowed:
            value += v3.variable_debt_balance(r) / r.asset_unit * r.price / 1e8
        total += value
        if r.asset.lower() not in priced_assets:
            missing += value
            if value > 0:
                gone.append(r.symbol)
    return (missing / total if total > 0 else 0.0), gone


def classify(pos: PositionState, priced_assets: set[str]) -> tuple[str, float, list[str]]:
    """``(status, missing_value_fraction, missing_symbols)`` for one freshly read position."""
    if not pos.reserves:
        return "no_position", 0.0, []
    frac, gone = missing_price_fraction(pos, priced_assets)
    if not pos.debts:
        return "no_debt", frac, gone
    if frac > MISSING_PRICE_LIMIT:
        return "excluded_price", frac, gone
    return "ok", frac, gone


def read_snapshot(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def load_snapshot(
    path: str | Path, statuses: tuple[str, ...] = ("ok",)
) -> list[PositionState]:
    """Positions with ``status in statuses``, in file order, rebuilt offline."""
    users = read_snapshot(path)["users"]
    return [
        position_from_dict(rec["position"])
        for rec in users.values()
        if rec["status"] in statuses and rec.get("position")
    ]


def status_counts(path: str | Path) -> dict[str, int]:
    counts = dict.fromkeys(STATUSES, 0)
    for rec in read_snapshot(path)["users"].values():
        counts[rec["status"]] += 1
    return counts
