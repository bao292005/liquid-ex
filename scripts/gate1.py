"""Gate 1: engine health factor vs ``pool.getUserAccountData`` on sampled cascade liquidations.

Both sides are read at the same block (end of N-1) with the same end-of-block prices, so
any difference is an engine bug or an unmodelled feature (eMode, custom price source,
dust), not a price-timing artefact. Usage: ``uv run python scripts/gate1.py [n] [seed]``.
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine import v3_rules as v3
from liqex.ingest.v3_position import read_account_data, read_position, read_reserve_registry

load_dotenv()
DATA = Path("data")
FIELDS = [
    "total_collateral_base",
    "total_debt_base",
    "avg_ltv",
    "avg_liquidation_threshold",
    "health_factor",
]


def main(n: int, seed: int) -> None:
    rows = json.loads((DATA / "cascade_liquidations_v3core.json").read_text())
    uses = Counter(r["user"] for r in rows)
    pool = [r for r in rows if uses[r["user"]] == 1]  # one row per borrower, no repeats
    sample = random.Random(seed).sample(pool, min(n, len(pool)))

    rpc = ArchiveRpc()
    registry = read_reserve_registry(rpc, V3_CORE, max(r["block"] for r in rows))
    results = []
    for i, r in enumerate(sample, 1):
        block = r["block"] - 1
        rec = {"tx": r["tx"], "user": r["user"], "block": block}
        try:
            pos = read_position(rpc, V3_CORE, registry, r["user"], block)
            mine = v3.calculate_account_data(pos)
            chain = read_account_data(rpc, V3_CORE, r["user"], block)
            rec["emode"] = pos.emode.category_id
            rec["hf_mine"], rec["hf_chain"] = mine.health_factor, chain.health_factor
            rec["diffs"] = {
                f: [getattr(mine, f), getattr(chain, f)]
                for f in FIELDS
                if getattr(mine, f) != getattr(chain, f)
            }
        except Exception as exc:  # noqa: BLE001 - record and keep going; failures are data
            rec["error"] = f"{type(exc).__name__}: {exc}"
        results.append(rec)
        print(
            f"{i}/{len(sample)} {'OK' if not rec.get('diffs') and 'error' not in rec else 'X'}",
            flush=True,
        )

    (DATA / "gate1_results.json").write_text(json.dumps(results, indent=1))
    errors = [x for x in results if "error" in x]
    bad = [x for x in results if x.get("diffs")]
    ok = len(results) - len(errors) - len(bad)
    print(f"\nexact: {ok}/{len(results)}  mismatched: {len(bad)}  errors: {len(errors)}")
    print("eMode mix:", Counter(x.get("emode") for x in results))
    for x in bad[:10]:
        print("MISMATCH", x["tx"], x["diffs"])
    for x in errors[:10]:
        print("ERROR", x["tx"], x["error"])


if __name__ == "__main__":
    main(
        int(sys.argv[1]) if len(sys.argv) > 1 else 200, int(sys.argv[2]) if len(sys.argv) > 2 else 0
    )
