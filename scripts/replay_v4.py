"""Gate 2: replay every scanned real V4 liquidation and report the exact-match rate."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.forensics.v4_gate2 import replay_event
from liqex.ingest.v4_liquidations import load_v4_liquidations, spoke_name

LOGS = ROOT / "data" / "v4_liquidation_logs.jsonl"
OUT = ROOT / "data" / "gate2_results.json"


def main() -> None:
    rpc = ArchiveRpc()
    events = load_v4_liquidations(LOGS)
    rows, mism = [], Counter()
    exact = 0
    for n, ev in enumerate(events, 1):
        r = replay_event(rpc, ev)
        exact += r.exact
        mism.update(r.mismatched)
        rows.append(
            {
                "tx": ev.tx_hash,
                "block": ev.block,
                "spoke": spoke_name(ev.spoke),
                "exact": r.exact,
                "mode": r.mode,
                "mismatched": r.mismatched,
                "error": r.error,
                "predicted": r.predicted,
                "actual": {f: getattr(ev, f) for f in r.predicted or ()},
            }
        )
        flag = "OK " if r.exact else "XX "
        print(
            f"{n:4}/{len(events)} {flag}{r.mode:7} {ev.tx_hash[:12]} {r.mismatched or r.error}",
            flush=True,
        )
    OUT.write_text(json.dumps(rows, indent=1))
    print(f"\nexact {exact}/{len(events)} = {exact / max(len(events), 1):.1%}")
    print("field mismatches:", dict(mism))


if __name__ == "__main__":
    sys.exit(main())
