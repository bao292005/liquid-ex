"""Replay sampled cascade liquidations through the engine and compare with the event.

Uses the same sample as ``gate1.py`` (same seed). For each liquidation the pre-tx
position is rebuilt with the prices the tx itself read, the engine is asked for the
event's own ``debtToCover``, and debt repaid / collateral to liquidator must equal the
event to the wei. Usage: ``uv run python scripts/replay_events.py [n] [seed]``.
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
from liqex.forensics.reconstruct import reconstruct
from liqex.ingest.v3_position import read_reserve_registry

load_dotenv()
DATA = Path("data")


def main(n: int, seed: int) -> None:
    rows = json.loads((DATA / "cascade_liquidations_v3core.json").read_text())
    uses = Counter(r["user"] for r in rows)
    pool = [r for r in rows if uses[r["user"]] == 1]
    sample = random.Random(seed).sample(pool, min(n, len(pool)))

    rpc = ArchiveRpc()
    registry = read_reserve_registry(rpc, V3_CORE, max(r["block"] for r in rows))
    results = []
    for i, r in enumerate(sample, 1):
        rec = {"tx": r["tx"], "user": r["user"], "block": r["block"]}
        try:
            rc = reconstruct(rpc, V3_CORE, r["tx"], user=r["user"], registry=registry)
            ev = rc.event
            acct = v3.calculate_account_data(rc.pre)
            # The event reports the debt *after* the contract capped it, so the original
            # request is unknown. Two requests are legitimate: exactly that amount, or
            # "more than allowed" (uint256.max), which the contract then caps by close
            # factor or by the borrower's collateral balance. Report which one matched.
            attempts = [("exact", ev.debt_to_cover), ("capped", v3.MAX_UINT256)]
            outcomes = [
                (mode, v3.simulate_liquidation(rc.pre, ev.collateral_asset, ev.debt_asset, ask))
                for mode, ask in attempts
            ]
            mode, out = next(
                (
                    (m, o)
                    for m, o in outcomes
                    if o.debt_to_liquidate == ev.debt_to_cover
                    and o.collateral_to_liquidator == ev.liquidated_collateral_amount
                ),
                (None, outcomes[0][1]),
            )
            rec["ask_mode"] = mode
            rec.update(
                hf_pre=acct.health_factor,
                emode=rc.pre.emode.category_id,
                receive_a_token=ev.receive_a_token,
                debt_ok=out.debt_to_liquidate == ev.debt_to_cover,
                coll_ok=out.collateral_to_liquidator == ev.liquidated_collateral_amount,
                debt_delta=out.debt_to_liquidate - ev.debt_to_cover,
                coll_delta=out.collateral_to_liquidator - ev.liquidated_collateral_amount,
            )
        except Exception as exc:  # noqa: BLE001 - failures are reported, not hidden
            rec["error"] = f"{type(exc).__name__}: {exc}"
        results.append(rec)
        ok = rec.get("debt_ok") and rec.get("coll_ok")
        print(f"{i}/{len(sample)} {'OK' if ok else 'X'}", flush=True)

    (DATA / "replay_results.json").write_text(json.dumps(results, indent=1))
    errors = [x for x in results if "error" in x]
    exact = [x for x in results if x.get("debt_ok") and x.get("coll_ok")]
    print(f"\nwei-exact: {len(exact)}/{len(results)}  errors: {len(errors)}")
    print("ask mode:", Counter(x.get("ask_mode") for x in results))
    print("HF<1 at tx time:", sum(1 for x in results if x.get("hf_pre", 10**19) < 10**18))
    for x in results:
        if "error" not in x and not (x["debt_ok"] and x["coll_ok"]):
            print(
                "DIFF",
                x["tx"],
                "debt",
                x["debt_delta"],
                "coll",
                x["coll_delta"],
                "emode",
                x["emode"],
            )
    for x in errors[:15]:
        print("ERROR", x["tx"], x["error"])


if __name__ == "__main__":
    main(
        int(sys.argv[1]) if len(sys.argv) > 1 else 200, int(sys.argv[2]) if len(sys.argv) > 2 else 0
    )
