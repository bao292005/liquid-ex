"""Gate 5: the health factor this project computes for a V4 wallet equals the one the spoke reports.

For every (wallet, spoke, block) the local ``engine/v4_account.account`` is compared with
``spoke.getUserAccountData`` read at the same block: health factor, total debt value and collateral
value must be identical. Three sources of states:

* every wallet that was ever liquidated on V4 (136), in all 13 spokes, at the current head block;
* a sample of the real liquidations, at block N-1 of the event and one day (7,200 blocks) earlier;
* nothing else: wallets are not invented.

The report lists coverage honestly. A gate that never meets a risk premium or a second collateral
asset says nothing about those branches, so the counts of such states are printed next to the pass
rate. Usage: ``uv run python scripts/v4_health_gate.py [n_events] [seed]``
-> ``data/v4_health_gate.json``.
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
from liqex.config.addresses import V4_SPOKES, V4_SPOKES_BY_NAME
from liqex.engine.v4_account import MAX_UINT, account, active_collateral_count, borrow_count
from liqex.ingest.v4_liquidations import load_v4_liquidations, spoke_name
from liqex.ingest.v4_position import read_chain_account, read_v4_position

DAY = 7_200


def check(rpc: ArchiveRpc, spoke, user: str, block: int, source: str) -> dict | None:
    chain_tuple = read_chain_account(rpc, spoke, user, block)
    pos = read_v4_position(rpc, spoke, user, block, account=chain_tuple)
    if pos is None:
        return None
    n_coll_chain, n_borrow_chain = chain_tuple[5], chain_tuple[6]
    local, chain = account(pos), pos.chain
    holds = pos.holdings
    return {
        "source": source,
        "spoke": spoke.name,
        "user": user,
        "block": block,
        "hf_equal": local.health_factor == chain.health_factor,
        "debt_equal": local.debt_value_ray == chain.debt_value_ray,
        "collateral_equal": local.collateral_value == chain.collateral_value,
        "counts_equal": (
            active_collateral_count(pos) == n_coll_chain and borrow_count(pos) == n_borrow_chain
        ),
        "has_debt": local.has_debt,
        "n_collateral": sum(h.is_collateral for h in holds),
        "n_debt": sum(h.is_borrowing for h in holds),
        "risk_premium": pos.risk_premium,
        "premium_shares": sum(h.premium_shares for h in holds),
        "local_hf": None if local.health_factor == MAX_UINT else local.health_factor / 1e18,
        "chain_hf": None if chain.health_factor == MAX_UINT else chain.health_factor / 1e18,
    }


def main(n_events: int, seed: int) -> None:
    rpc = ArchiveRpc()
    events = load_v4_liquidations(ROOT / "data" / "v4_liquidation_logs.jsonl")
    users = list(dict.fromkeys(e.user for e in events))
    head = rpc.block_number()
    rows: list[dict] = []
    t0 = time.time()

    print(f"head {head}: {len(users)} wallets x {len(V4_SPOKES)} spokes", flush=True)
    for i, user in enumerate(users, 1):
        for spoke in V4_SPOKES:
            r = check(rpc, spoke, user, head, "live")
            if r:
                rows.append(r)
        if i % 25 == 0:
            print(f"  live {i}/{len(users)}  {time.time() - t0:.0f}s", flush=True)

    sample = random.Random(seed).sample(events, min(n_events, len(events)))
    for i, ev in enumerate(sample, 1):
        spoke = V4_SPOKES_BY_NAME[spoke_name(ev.spoke)]
        for block in (ev.block - 1, ev.block - 1 - DAY):
            r = check(rpc, spoke, ev.user, block, "history")
            if r:
                rows.append(r)
        if i % 25 == 0:
            print(f"  history {i}/{len(sample)}  {time.time() - t0:.0f}s", flush=True)

    (ROOT / "data" / "v4_health_gate.json").write_text(json.dumps(rows, indent=1))
    report(rows)


def report(rows: list[dict]) -> None:
    n = len(rows)

    def ok_row(r: dict) -> bool:
        return r["hf_equal"] and r["debt_equal"] and r["collateral_equal"] and r["counts_equal"]

    bad = [r for r in rows if not ok_row(r)]
    print(f"\nstates compared: {n}   mismatches: {len(bad)}")
    for source in ("live", "history"):
        g = [r for r in rows if r["source"] == source]
        ok = sum(ok_row(r) for r in g)
        print(
            f"  {source:8} {ok}/{len(g)} identical (HF, debt, collateral, collateral/borrow counts)"
        )
    print("coverage (what the gate actually exercised):")
    print(f"  with debt                : {sum(r['has_debt'] for r in rows)}")
    print(f"  no debt (HF = max)       : {sum(not r['has_debt'] for r in rows)}")
    print(f"  2+ collateral reserves   : {sum(r['n_collateral'] >= 2 for r in rows)}")
    print(f"  2+ debt reserves         : {sum(r['n_debt'] >= 2 for r in rows)}")
    print(f"  risk premium > 0         : {sum(r['risk_premium'] > 0 for r in rows)}")
    print(f"  premium shares > 0       : {sum(r['premium_shares'] > 0 for r in rows)}")
    spokes = sorted({r["spoke"] for r in rows})
    print(f"  spokes covered           : {len(spokes)} {spokes}")
    print(f"  distinct wallets         : {len({r['user'] for r in rows})}")
    for r in bad[:10]:
        print(
            "  MISMATCH",
            {k: r[k] for k in ("source", "spoke", "user", "block", "local_hf", "chain_hf")},
        )


if __name__ == "__main__":
    main(
        int(sys.argv[1]) if len(sys.argv) > 1 else 100, int(sys.argv[2]) if len(sys.argv) > 2 else 0
    )
