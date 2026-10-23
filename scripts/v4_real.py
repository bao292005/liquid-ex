"""Phase 4: over-liquidation measured on every real Aave V4 liquidation (n = 235 events).

Usage: ``uv run python scripts/v4_real.py``  ->  ``data/v4_real_analysis.json`` + printed summary.
Replay modes come from ``data/gate2_results.json`` (all 235 exact), so each event is rebuilt with
the very state that reproduced it wei for wei.
"""

from __future__ import annotations

import json
import statistics as stats
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.forensics.v4_excess import V4Excess, analyse, state_for_mode, symbol_table
from liqex.ingest.v4_liquidations import load_v4_liquidations

DATA = ROOT / "data"


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(int(q * len(xs)), len(xs) - 1)]


def summarize(rows: list[V4Excess]) -> None:
    n = len(rows)
    print(f"\nV4 real liquidations: {n} events, {len({r.tx for r in rows})} tx")
    print(f"  mode: target {sum(not r.capped for r in rows)}, capped {sum(r.capped for r in rows)}")
    print(f"  fully closed out: {sum(r.full_close for r in rows)}")
    print(f"  debt repaid ${sum(r.debt_usd for r in rows):,.0f}")

    reach = [r for r in rows if r.min_debt_usd]
    ratios = [r.ratio_vs_min for r in reach]
    over = [x for x in ratios if x > 1.05]
    print(f"\nvs minimum to HF=1.0 ({len(reach)} reachable):")
    print(f"  over-liquidated (>1.05x): {len(over)}/{len(reach)} = {len(over) / len(reach):.0%}")
    print(f"  ratio median {stats.median(ratios):.2f}x  p90 {pct(ratios, 0.9):.2f}x")
    print(f"  excess bonus ${sum(r.excess_bonus_usd for r in reach):,.0f}")

    tgt = [r.ratio_vs_target for r in rows if r.target_debt_usd]
    print("\nvs the V4 target (how much of the allowed repayment was actually used):")
    print(
        f"  ratio median {stats.median(tgt):.2f}  p10 {pct(tgt, 0.1):.2f}  p90 {pct(tgt, 0.9):.2f}"
    )
    print(f"  at/above target (>=0.99): {sum(x >= 0.99 for x in tgt)}/{len(tgt)}")

    after = [r.hf_after for r in rows if r.hf_after is not None]
    print(f"\nHF before: median {stats.median(r.hf_before for r in rows):.3f}")
    print(
        f"HF after:  median {stats.median(after):.3f}  p10 {pct(after, 0.1):.3f}  "
        f"below 1.0 again: {sum(x < 1 for x in after)}/{len(after)} (+{n - len(after)} closed out)"
    )

    rates = [r.realized_bonus_rate * 100 for r in rows]
    print(
        f"\nrealized bonus rate: median {stats.median(rates):.2f}%  min {min(rates):.2f}%  "
        f"max {max(rates):.2f}%  (V3 flat reference: 5.00%)"
    )
    print(
        "liquidator share of seized collateral: "
        f"median {stats.median(r.liquidator_share for r in rows):.1%}"
    )

    print("\nby spoke / collateral:")
    keys = sorted({(r.spoke, r.collateral) for r in rows})
    print(f"  {'spoke/coll':22} {'n':>3} {'bonus%':>7} {'HFafter':>8} {'vs_min':>7} {'vs_tgt':>7}")
    for spoke, coll in keys:
        g = [r for r in rows if (r.spoke, r.collateral) == (spoke, coll)]
        aft = [r.hf_after for r in g if r.hf_after is not None]
        rm = [r.ratio_vs_min for r in g if r.min_debt_usd]
        print(
            f"  {spoke + '/' + coll:22} {len(g):>3} "
            f"{stats.median(x.realized_bonus_rate * 100 for x in g):>7.2f} "
            f"{(stats.median(aft) if aft else float('nan')):>8.3f} "
            f"{(stats.median(rm) if rm else float('nan')):>7.2f} "
            f"{stats.median(x.ratio_vs_target for x in g):>7.2f}"
        )


def _record(r: V4Excess) -> dict:
    """Dataclass fields plus the derived properties, so later analysis needs no recomputation."""
    return {
        **asdict(r),
        "ratio_vs_min": r.ratio_vs_min,
        "ratio_vs_target": r.ratio_vs_target,
        "excess_bonus_usd": r.excess_bonus_usd,
        "capped": r.capped,
    }


def main() -> None:
    rpc = ArchiveRpc()
    events = load_v4_liquidations(DATA / "v4_liquidation_logs.jsonl")
    results = json.loads((DATA / "gate2_results.json").read_text())
    symbols = symbol_table(DATA / "v4_params.json")
    assert len(events) == len(results)
    rows = []
    for ev, res in zip(events, results, strict=True):
        assert res["tx"] == ev.tx_hash and res["exact"], (res["tx"], ev.tx_hash)
        st = state_for_mode(rpc, ev, res["mode"])
        rows.append(analyse(ev, st, res["mode"], symbols))
        if len(rows) % 25 == 0:
            print(f"{len(rows)}/{len(events)}", flush=True)
    (DATA / "v4_real_analysis.json").write_text(json.dumps([_record(r) for r in rows], indent=1))
    summarize(rows)


if __name__ == "__main__":
    main()
