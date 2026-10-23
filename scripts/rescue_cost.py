"""How much would it have cost the borrower to avoid each liquidation?

Per liquidation: rebuild the position as the tx saw it, then take the cheapest single action that
lifts HF to 1.0: supplying more of one collateral asset, or repaying part of one debt
(``engine/survival``). Compared with what the liquidation actually cost the borrower (the bonus).

Usage: ``uv run python scripts/rescue_cost.py <rows.json> <name>`` -> ``data/rescue_<name>.jsonl``
(resumes on rerun). Report: ``uv run python scripts/rescue_cost.py --report <name> [...]``.

Not modelled (see ``engine/survival``): supply/borrow caps, frozen reserves, the borrower's wallet
balance. Amounts are the protocol-side minimum at the tx's own state; a borrower acting earlier
would have faced a higher HF and needed less.
"""

from __future__ import annotations

import json
import statistics as stats
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine import v3_rules as v3
from liqex.engine.survival import repay_needed, top_up_needed
from liqex.forensics.attribution import explain
from liqex.forensics.reconstruct import reconstruct
from liqex.ingest.v3_position import read_reserve_registry

USD = 1e8


def analyse(rpc: ArchiveRpc, registry, row: dict) -> dict:
    rc = reconstruct(
        rpc, V3_CORE, row["tx"], user=row["user"], log_index=row.get("log_index"), registry=registry
    )
    pre = rc.pre
    ex = explain(pre, rc.event)
    acct = v3.calculate_account_data(pre)
    tops = [r for r in (top_up_needed(pre, c.asset) for c in pre.collaterals) if r.reachable]
    repays = [r for r in (repay_needed(pre, d.asset) for d in pre.debts) if r.reachable]
    best_top = min(tops, key=lambda r: r.amount_base, default=None)
    best_repay = min(repays, key=lambda r: r.amount_base, default=None)
    return {
        "tx": row["tx"],
        "user": row["user"],
        "log_index": rc.event.log_index,
        "block": rc.event.block,
        "hf_pre": acct.health_factor / 1e18,
        "collateral_base": acct.total_collateral_base,
        "debt_base": acct.total_debt_base,
        "bonus_base": ex.waterfall.bonus_base,
        "seized_base": ex.waterfall.collateral_seized_base,
        "top_up_base": best_top.amount_base if best_top else None,
        "top_up_asset": best_top.symbol if best_top else None,
        "repay_base": best_repay.amount_base if best_repay else None,
        "repay_asset": best_repay.symbol if best_repay else None,
    }


def run(src: str, name: str) -> None:
    rows = json.loads(Path(src).read_text())
    seen = set()
    for r in rows:
        r["repeat_in_block"] = (r["user"], r["block"]) in seen
        seen.add((r["user"], r["block"]))
    out = ROOT / "data" / f"rescue_{name}.jsonl"
    done = set()
    if out.exists():
        done = {(j["tx"], j["user"], j.get("log_index")) for j in map(json.loads, out.open())}
    todo = [r for r in rows if (r["tx"], r["user"], r.get("log_index")) not in done]
    rpc = ArchiveRpc()
    registry = read_reserve_registry(rpc, V3_CORE, max(r["block"] for r in rows))
    print(f"{name}: {len(rows)} rows, {len(todo)} to do", flush=True)
    t0 = time.time()
    with out.open("a") as fh:
        for i, r in enumerate(todo, 1):
            try:
                rec = analyse(rpc, registry, r)
            except Exception as exc:  # noqa: BLE001 - failures are reported, not hidden
                rec = {
                    "tx": r["tx"],
                    "user": r["user"],
                    "log_index": r.get("log_index"),
                    "error": f"{type(exc).__name__}: {exc}"[:200],
                }
            rec["repeat_in_block"] = r["repeat_in_block"]
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            if i % 25 == 0 or i == len(todo):
                print(f"{i}/{len(todo)}  {(time.time() - t0) / i:.1f}s/row", flush=True)


def q(xs: list[float], f: float) -> float:
    xs = sorted(xs)
    return xs[min(int(f * len(xs)), len(xs) - 1)]


def report(name: str) -> None:
    rows = [json.loads(line) for line in (ROOT / "data" / f"rescue_{name}.jsonl").open()]
    errors = sum("error" in r for r in rows)
    ok = [r for r in rows if "error" not in r and not r["repeat_in_block"]]
    print(f"\n=== rescue cost: {name} === rows {len(rows)}, errors {errors}, analysed {len(ok)}")
    safe = [r for r in ok if r["hf_pre"] >= 1.0]
    live = [r for r in ok if r["hf_pre"] < 1.0 and r["top_up_base"] is not None]
    print(f"  already HF>=1 at tx (nothing needed): {len(safe)};  rescuable by top-up: {len(live)}")
    if not live:
        return
    # "Hopeless": the top-up exceeds the whole debt, i.e. the collateral is already worthless
    # next to the debt (bad-debt territory). Counted, but kept out of ratios and totals.
    hopeless = [r for r in live if r["top_up_base"] > r["debt_base"]]
    live = [r for r in live if r["top_up_base"] <= r["debt_base"]]
    print(
        f"  hopeless (top-up > the whole debt, bad-debt-like): {len(hopeless)}; kept: {len(live)}"
    )
    if not live:
        return
    pct = [100 * r["top_up_base"] / r["collateral_base"] for r in live]
    ratio = [r["top_up_base"] / r["bonus_base"] for r in live if r["bonus_base"] > 0]
    print(
        f"  top-up as % of the collateral held: median {stats.median(pct):.2f}%  "
        f"p90 {q(pct, 0.9):.2f}%  max {max(pct):.1f}%"
    )
    print(
        "  NOTE: a top-up is capital the borrower keeps owning; the bonus is value lost. The ratio\n"
        "  below compares the liquidity needed with the loss avoided, it is not a cost comparison."
    )
    print(
        f"  top-up / bonus lost: median {stats.median(ratio):.2f}x  p90 {q(ratio, 0.9):.2f}x  "
        f"(below 1: the loss avoided exceeds the capital needed)"
    )
    cheaper = sum(x < 1 for x in ratio)
    print(
        f"  loss avoided exceeds capital needed: {cheaper}/{len(ratio)} = {cheaper / len(ratio):.0%}"
    )
    tot_top = sum(r["top_up_base"] for r in live) / USD
    tot_bonus = sum(r["bonus_base"] for r in live) / USD
    print(f"  liquidity needed in total ${tot_top:,.0f}; bonus lost in total ${tot_bonus:,.0f}")
    rp = [100 * r["repay_base"] / r["debt_base"] for r in live if r["repay_base"] is not None]
    print(f"  repay instead, as % of debt: median {stats.median(rp):.2f}%  p90 {q(rp, 0.9):.2f}%")
    for lo, hi in [(0, 0.95), (0.95, 0.99), (0.99, 1.0)]:
        g = [100 * r["top_up_base"] / r["collateral_base"] for r in live if lo <= r["hf_pre"] < hi]
        if g:
            print(
                f"  HF [{lo:.2f},{hi:.2f}): n={len(g):5} median top-up {stats.median(g):.2f}% of collateral"
            )


if __name__ == "__main__":
    if sys.argv[1] == "--report":
        for n in sys.argv[2:]:
            report(n)
    else:
        run(sys.argv[1], sys.argv[2])
