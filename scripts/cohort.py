"""Phase 3 batch: V3 over-liquidation and the V4 counterfactual for every liquidation in a window.

Per liquidation: rebuild the pre-tx position (tx-trace prices), measure the excess over the
minimum liquidation, then replay it under every live V4 spoke that lists the collateral.
Appends one JSON line per liquidation to ``data/cohort_<name>.jsonl`` and resumes on rerun.

Usage: ``uv run python scripts/cohort.py <rows.json> <name> [n] [seed]``
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine import v3_rules as v3
from liqex.forensics.attribution import explain
from liqex.forensics.reconstruct import reconstruct
from liqex.forensics.v4_what_if import actual_v3_outcome, load_spoke_configs, what_if_v4
from liqex.ingest.v3_position import read_reserve_registry


def _finite_hf(hf: int) -> int | None:
    """No debt left means HF = uint256.max; store ``None`` (position fully closed out)."""
    return None if hf >= 2**128 else hf


def analyse(rpc: ArchiveRpc, registry, row: dict) -> dict:
    rc = reconstruct(
        rpc, V3_CORE, row["tx"], user=row["user"], log_index=row.get("log_index"), registry=registry
    )
    ev, pre = rc.event, rc.pre
    ex = explain(pre, ev)
    w, x = ex.waterfall, ex.excess
    coll, debt = pre.reserve(ev.collateral_asset), pre.reserve(ev.debt_asset)
    out = {
        "tx": row["tx"],
        "user": row["user"],
        "block": ev.block,
        "log_index": ev.log_index,
        "coll": coll.symbol,
        "debt": debt.symbol,
        "emode": pre.emode.category_id,
        "receive_a_token": ev.receive_a_token,
        "hf_pre": ex.health_factor_before,
        "hf_after_v3": _finite_hf(x.actual_hf_after),
        "hf_after_min": _finite_hf(x.minimum_hf_after),
        "engine_exact": w.engine_matches_event,
        "v3_debt_repaid_base": w.collateral_seized_base - w.bonus_base,
        "v3_seized_base": w.collateral_seized_base,
        "v3_bonus_bps": coll.liquidation_bonus,
        "min_reachable": x.minimum.reachable,
        "over_ratio": x.over_liquidation_ratio if x.minimum.reachable else None,
        "excess_collateral_base": x.excess_collateral_base,
        "excess_bonus_base": x.excess_bonus_base,
        "v4": [],
    }
    v3_actual = actual_v3_outcome(ev, w.protocol_fee, coll.liquidation_bonus)
    for r in what_if_v4(pre, ev, v3_actual, load_spoke_configs(coll.symbol)):
        if r.result is None:
            out["v4"].append({"spoke": r.spoke, "skipped": r.skipped})
            continue
        c = r.result
        out["v4"].append(
            {
                "spoke": r.spoke,
                "loss_v4_base": c.borrower_loss_v4_base,
                "loss_v3_base": c.borrower_loss_v3_base,
                "delta_base": c.loss_delta_base,
                "debt_repaid_v4_base": c.v4_debt_repaid_base,
                "seized_v4_base": c.v4_collateral_seized_base,
                "bonus_v4_bps": c.v4_bonus_bps,
                "forced_full": c.v4_outcome.forced_full_by_dust,
                "hf_after_v4": _finite_hf(
                    v3.calculate_account_data(v3.apply_liquidation(pre, c.v4_outcome)).health_factor
                ),
            }
        )
    return out


def main(src: str, name: str, n: int | None, seed: int) -> None:
    rows = json.loads(Path(src).read_text())
    rows.sort(key=lambda r: (r["block"], r.get("log_index", 0)))
    seen: set[tuple[str, int]] = set()
    for r in rows:  # a user liquidated twice in one block: the 2nd pre-state is not block N-1
        key = (r["user"], r["block"])
        r["repeat_in_block"] = key in seen
        seen.add(key)
    if n is not None and n < len(rows):
        rows = sorted(random.Random(seed).sample(rows, n), key=lambda r: r["block"])

    out = ROOT / "data" / f"cohort_{name}.jsonl"
    done = set()
    if out.exists():
        done = {(j["tx"], j["user"], j.get("log_index")) for j in map(json.loads, out.open())}
    rpc = ArchiveRpc()
    registry = read_reserve_registry(rpc, V3_CORE, max(r["block"] for r in rows))
    t0 = time.time()
    todo = [r for r in rows if (r["tx"], r["user"], r.get("log_index")) not in done]
    print(f"{name}: {len(rows)} rows, {len(todo)} to do", flush=True)
    with out.open("a") as fh:
        for i, r in enumerate(todo, 1):
            try:
                rec = analyse(rpc, registry, r)
            except Exception as exc:  # noqa: BLE001 - failures are reported, not hidden
                rec = {
                    "tx": r["tx"],
                    "user": r["user"],
                    "block": r["block"],
                    "log_index": r.get("log_index"),
                    "error": f"{type(exc).__name__}: {exc}"[:300],
                }
            rec["repeat_in_block"] = r["repeat_in_block"]
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            if i % 25 == 0 or i == len(todo):
                print(f"{i}/{len(todo)}  {(time.time() - t0) / i:.1f}s/row", flush=True)


if __name__ == "__main__":
    main(
        sys.argv[1],
        sys.argv[2],
        int(sys.argv[3]) if len(sys.argv) > 3 else None,
        int(sys.argv[4]) if len(sys.argv) > 4 else 0,
    )
