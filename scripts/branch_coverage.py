"""Which V4 liquidation branches do the real events exercise? (Gate 2 coverage report)

Re-reads each event's replay state (cached eth_calls) with the mode that reproduced it, then
re-runs the engine with the dust threshold zeroed to see whether the dust rules changed the
outcome, and inspects the premium / full-collateral branches directly.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.rpc import ArchiveRpc
from liqex.engine import v4_liquidation as eng
from liqex.forensics.v4_gate2 import MAX_UINT, _trace_prices
from liqex.ingest.v4_liquidations import load_v4_liquidations
from liqex.ingest.v4_state import read_replay_state


def main() -> None:
    rpc = ArchiveRpc()
    events = {
        e.tx_hash: e for e in load_v4_liquidations(ROOT / "data" / "v4_liquidation_logs.jsonl")
    }
    rows = json.loads((ROOT / "data" / "gate2_results.json").read_text())
    c: Counter = Counter()
    real_threshold = eng.DUST_LIQUIDATION_THRESHOLD
    seen: set[tuple[str, int]] = set()
    for row in rows:
        ev = events[row["tx"]]
        source, mode = row["mode"].split("/")
        ts = ev.timestamp or rpc.get_block_timestamp(ev.block)
        prices = _trace_prices(rpc, ev) if source == "trace" else None
        ask = MAX_UINT if mode == "target" else ev.debt_amount_restored
        st = read_replay_state(rpc, ev, ev.block - 1, ask, ts, prices)
        a = eng.calculate_liquidation_amounts(st.inputs, st.hub)
        eng.DUST_LIQUIDATION_THRESHOLD = 0
        try:
            b = eng.calculate_liquidation_amounts(st.inputs, st.hub)
        finally:
            eng.DUST_LIQUIDATION_THRESHOLD = real_threshold
        c["total"] += 1
        c["dust_changed_outcome"] += a != b
        c["full_debt_repaid"] += a.drawn_shares_to_liquidate == st.inputs.drawn_shares
        c["all_collateral_seized"] += a.collateral_shares_to_liquidate == st.inputs.supplied_shares
        c["premium_debt_nonzero"] += st.inputs.premium_debt_ray > 0
        c["premium_liquidated"] += a.premium_debt_ray_to_liquidate > 0
        c["bonus_above_min"] += a.liquidation_bonus > 10000
        c[f"mode_{mode}"] += 1
        seen.add((row["spoke"], ev.collateral_reserve_id))
    print(json.dumps(c, indent=1))
    print("distinct (spoke, collateral reserve):", len(seen))


if __name__ == "__main__":
    main()
