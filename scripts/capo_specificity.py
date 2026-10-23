"""False-positive check: run the oracle-vs-rate detector at every cohort liquidation block.

Usage: ``uv run python scripts/capo_specificity.py <cohort-name> [...]``
Reads ``data/cohort_<name>.jsonl`` and checks each yield-bearing asset involved (as collateral or
debt) at the liquidation block. In a quiet window the expected count of anomalies is zero.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.forensics.capo import YIELD_ASSETS, check_at_block

BY_SYMBOL = {a.symbol: a for a in YIELD_ASSETS}


def main(names: list[str]) -> None:
    rpc = ArchiveRpc()
    for name in names:
        pairs = set()
        with (ROOT / "data" / f"cohort_{name}.jsonl").open() as fh:
            for line in fh:
                row = json.loads(line)
                if "block" not in row:
                    continue
                for sym in (row["coll"], row["debt"]):
                    if sym in BY_SYMBOL:
                        pairs.add((row["block"], sym))
        checks = [(b, s, check_at_block(rpc, V3_CORE, BY_SYMBOL[s], b)) for b, s in sorted(pairs)]
        bad = [(b, s, c) for b, s, c in checks if c.anomalous]
        devs = [abs(c.deviation_bps) for _, _, c in checks]
        print(
            f"{name}: {len(checks)} (block, asset) checks, anomalies {len(bad)}, "
            f"max |deviation| {max(devs, default=0)} bps"
        )
        for b, s, c in bad[:20]:
            print(f"  block {b} {s} {c.deviation_bps:+d} bps")


if __name__ == "__main__":
    main(sys.argv[1:])
