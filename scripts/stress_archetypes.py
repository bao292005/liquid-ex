"""Stress test of a few common hand-built positions through the two real crash price paths (plan M24).

Usage::

    uv run python scripts/stress_archetypes.py --dry-run
    uv run python scripts/stress_archetypes.py
    uv run python scripts/stress_archetypes.py --out data/stress_archetypes.json

Offline: reads ``data/price_paths/{oct2025,jan2026}.json`` and ``data/v4_params.json``; no RPC.
Each archetype runs under (1) its own V4 spoke rules, (2) every pinned V4 spoke that lists its
collateral and debt (``compare_spokes``, label *Giả định*), (3) V3 Core rules if the archetype has a V3
form with parameters verified in this repo. Nothing here says "better" or "worse".
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from liqex.copilot.stress_service import (
    PIN_BLOCK,
    USD8,
    USDC,
    WETH,
    WSTETH,
    _holding,
    sample_position,
)
from liqex.engine.math import RAY
from liqex.engine.stress import StressRun, compare_spokes, run_v3, run_v4
from liqex.engine.types import PositionState, ReserveState
from liqex.engine.v4_account import V4Position
from liqex.engine.v4_rules import (
    BLUECHIP_WETH,
    LIDO_E_WSTETH,
    LIVE_SPOKE_CONFIGS,
    MAIN_WETH,
    V4LiquidationConfig,
)
from liqex.ingest import price_path as pp

ROOT = Path(__file__).resolve().parents[1]
WBTC = "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599"
SECONDS_PER_BLOCK = 12
SPOKE_OF_CONFIG = {BLUECHIP_WETH.label: "BlueChip", MAIN_WETH.label: "Main", LIDO_E_WSTETH.label: "LidoE"}
"""Pinned config label -> spoke name in ``data/v4_params.json``."""


@dataclass(frozen=True)
class Archetype:
    id: str
    label: str
    collateral: str
    """Underlying address of the collateral (also the key in the price path)."""
    debt: str
    start_hf: float
    build_v4: Callable[[], tuple[V4Position, dict[int, str]]]
    build_v3: Callable[[], PositionState] | None = None


def _v3_reserve(asset: str, symbol: str, dec: int, price_usd: int, rid: int, *, supplied: int = 0, borrowed: int = 0):
    # LT 8300 and bonus 10500 are V3 Core's WETH values (PROGRESS.md); ltv does not affect liquidation.
    return ReserveState(
        asset=asset, symbol=symbol, decimals=dec, reserve_id=rid, price=price_usd * USD8,
        ltv=8_000, liquidation_threshold=8_300 if supplied else 0, liquidation_bonus=10_500,
        liquidation_protocol_fee=1_000, normalized_income=RAY, normalized_debt=RAY,
        scaled_a_token_balance=supplied, scaled_variable_debt=borrowed,
        used_as_collateral=supplied > 0, is_borrowed=borrowed > 0,
    )  # fmt: skip


def _eth_usdc_v3(hf: float) -> PositionState:
    """10 WETH at $2,000 against USDC, same starting HF as the V4 sample (V3 Core LT 83%)."""
    debt_usd = int(10 * 2_000 * 8_300 / 10_000 / hf)
    return PositionState(
        user="0x" + "00" * 20, block=PIN_BLOCK, market="V3 Core",
        reserves=(
            _v3_reserve(WETH, "WETH", 18, 2_000, 0, supplied=10 * 10**18),
            _v3_reserve(USDC, "USDC", 6, 1, 1, borrowed=debt_usd * 10**6),
        ),
    )  # fmt: skip


def _wbtc_usdc_v4(hf: float) -> tuple[V4Position, dict[int, str]]:
    """1 WBTC at $100,000 against USDC in Main (WBTC collateral factor 7800, data/v4_params.json)."""
    cfg = MAIN_WETH
    coll = _holding(0, "WBTC", 8, 100_000, cfg, cf=7_800, supplied=10**8)
    debt = _holding(1, "USDC", 6, 1, cfg, drawn=int(100_000 * 0.78 / hf) * 10**6)
    pos = V4Position(
        spoke="Sample/Main", user="0x" + "00" * 20, block=PIN_BLOCK, holdings=(coll, debt),
        target_health_factor=cfg.target_health_factor,
        health_factor_for_max_bonus=cfg.health_factor_for_max_bonus,
        liquidation_bonus_factor=cfg.liquidation_bonus_factor,
    )  # fmt: skip
    return pos, {0: WBTC, 1: USDC}


def _eth_usdc(hf_id: str, hf: float) -> Archetype:
    return Archetype(
        id=f"eth_usdc_{hf_id}", label=f"10 WETH thế chấp, vay USDC, HF {hf:.1f}", collateral=WETH, debt=USDC,
        start_hf=hf, build_v4=lambda: sample_position(f"eth_usdc_{hf_id}"), build_v3=lambda: _eth_usdc_v3(hf),
    )  # fmt: skip


ARCHETYPES: tuple[Archetype, ...] = (
    _eth_usdc("hf12", 1.2),
    _eth_usdc("hf15", 1.5),
    _eth_usdc("hf20", 2.0),
    Archetype(
        id="wsteth_weth_hf12", label="100 wstETH thế chấp, vay WETH, HF 1.2", collateral=WSTETH, debt=WETH,
        start_hf=1.2, build_v4=lambda: sample_position("wsteth_weth_hf12"),
    ),
    Archetype(
        id="wbtc_usdc_hf15", label="1 WBTC thế chấp, vay USDC, HF 1.5", collateral=WBTC, debt=USDC,
        start_hf=1.5, build_v4=lambda: _wbtc_usdc_v4(1.5),
    ),
)
SCENARIOS = tuple(pp.SCENARIOS)
CONFIGS: dict[str, V4LiquidationConfig] = {c.label: c for c in LIVE_SPOKE_CONFIGS}


def load_listings(file: Path | None = None) -> dict[str, set[str]]:
    """``spoke name -> {lower-case underlying}`` of every reserve the spoke lists (small file, offline)."""
    payload = json.loads((file or ROOT / "data" / "v4_params.json").read_text())
    return {s["spoke"]: {r["underlying"].lower() for r in s["reserves"]} for s in payload["spokes"]}


def eligible_configs(a: Archetype, listings: dict[str, set[str]]) -> list[V4LiquidationConfig]:
    """Pinned configs whose spoke lists both the collateral and the debt asset of ``a``."""
    need = {a.collateral.lower(), a.debt.lower()}
    return [c for c in LIVE_SPOKE_CONFIGS if need <= listings.get(SPOKE_OF_CONFIG[c.label], set())]


def _dry_run(listings: dict[str, set[str]]) -> None:
    print("Vị thế mẫu:")
    for a in ARCHETYPES:
        spokes = ", ".join(c.label for c in eligible_configs(a, listings)) or "(không spoke nào)"
        v3 = "V3 Core" if a.build_v3 else "không (chưa có tham số V3 đã kiểm chứng)"
        print(f"  {a.id}: {a.label}\n    V4 spoke gốc (Sample/*) + compare_spokes: {spokes}\n    V3: {v3}")
    print("Kịch bản:", ", ".join(f"{s} ({pp.plan_calls(s)} điểm)" for s in SCENARIOS))


KIND_OWN = "Mẫu (luật spoke gốc)"
KIND_V3 = "Mẫu (luật V3 Core)"
KIND_ASSUMED = "Giả định (nếu ở spoke này)"


def summarize(run: StressRun, kind: str, start: int) -> dict:
    """One table row from a :class:`StressRun`; an infeasible run keeps its reason and no numbers."""
    row = {"rules": run.rules, "spoke": run.spoke, "kind": kind, "flags": list(run.flags)}
    if "infeasible" in run.flags:
        return {**row, "infeasible": True, "reason": run.stop_reasons[0]["reason"]}
    t = run.totals
    first = t["first_liquidation_block"]
    return {
        **row,
        "infeasible": False,
        "liquidated": t["n_liquidations"] > 0,
        "first_block": first,
        "first_offset_min": None if first is None else (first - start) * SECONDS_PER_BLOCK / 60,
        "n_liquidations": t["n_liquidations"],
        "debt_repaid_usd": t["debt_repaid_usd"],
        "bonus_lost_usd": t["bonus_lost_usd"],
        "protocol_fee_usd": t["protocol_fee_usd"],
        "min_hf": t["min_hf"],
        "hf_after_last": run.events[-1]["hf_after"] if run.events else None,
        "missing_value_pct": run.missing_value_pct,
        "stop_reasons": run.stop_reasons,
    }


def run_archetype(a: Archetype, path: pp.PricePath, listings: dict[str, set[str]]) -> list[dict]:
    """Rows for one archetype on one path: own V4 spoke, V3 (if any), then each eligible spoke."""
    pos, under = a.build_v4()
    rows = [summarize(run_v4(pos, path, underlying=under), KIND_OWN, path.start)]
    if a.build_v3 is not None:
        rows.append(summarize(run_v3(a.build_v3(), path), KIND_V3, path.start))
    for run in compare_spokes(pos, path, eligible_configs(a, listings), underlying=under):
        rows.append(summarize(run, KIND_ASSUMED, path.start))
    return rows


def run_all(base: Path | None = None, listings: dict[str, set[str]] | None = None) -> dict:
    listings = listings if listings is not None else load_listings()
    out: dict = {"pin_block": PIN_BLOCK, "scenarios": {}}
    for scenario in SCENARIOS:
        file = pp.file_for(scenario, base or pp.PRICE_PATH_DIR)
        if not file.exists():
            out["scenarios"][scenario] = {"error": f"thiếu {file.name}: chạy scripts/build_price_paths.py"}
            continue
        path = pp.load_file(file)
        out["scenarios"][scenario] = {
            "start": path.start, "end": path.end, "step": path.step, "n_points": path.n_points,
            "archetypes": {a.id: {"label": a.label, "rows": run_archetype(a, path, listings)} for a in ARCHETYPES},
        }  # fmt: skip
    return out


HEADER = (
    "| Luật / spoke | Nhãn | Bị thanh lý? | Lần đầu (block, +giờ:phút từ đầu cửa sổ) | Số lần | Nợ bị trả (USD) "
    "| Thưởng mất, đã gồm phí (USD) | Phí giao thức (USD) | HF thấp nhất | HF sau lần thanh lý cuối "
    "| % giá trị thiếu đường giá |"
)


def _first(row: dict) -> str:
    m = row["first_offset_min"]
    return "—" if m is None else f"{row['first_block']:,} (+{int(m) // 60}:{int(m) % 60:02d})"


def _row_md(r: dict) -> str:
    head = f"| {r['spoke']} | {r['kind']} |"
    if r["infeasible"]:
        return f"{head} không áp dụng được: {r['reason']} | | | | | | | | |"
    hf = "—" if r["min_hf"] is None else f"{r['min_hf']:.4f}"
    after = "—" if r["hf_after_last"] is None else f"{r['hf_after_last']:.4f}"
    return (
        f"{head} {'có' if r['liquidated'] else 'không'} | {_first(r)} | {r['n_liquidations']} "
        f"| {r['debt_repaid_usd']:,.2f} | {r['bonus_lost_usd']:,.2f} | {r['protocol_fee_usd']:,.2f} "
        f"| {hf} | {after} | {r['missing_value_pct']:.2f} |"
    )


def render_markdown(result: dict) -> str:
    out: list[str] = []
    for scenario, sc in result["scenarios"].items():
        out.append(f"### {scenario}")
        if "error" in sc:
            out += [sc["error"], ""]
            continue
        out.append(f"Block {sc['start']:,}–{sc['end']:,}, bước {sc['step']} block, {sc['n_points']} điểm.\n")
        for aid, a in sc["archetypes"].items():
            out += [f"**{aid}** — {a['label']}", "", HEADER, "|" + "---|" * 11]
            out += [_row_md(r) for r in a["rows"]] + [""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="in danh sách, không đọc đường giá")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "stress_archetypes.json")
    args = ap.parse_args(argv)
    if args.dry_run:
        _dry_run(load_listings())
        return 0
    result = run_all()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(render_markdown(result))
    print(f"Đã ghi {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
