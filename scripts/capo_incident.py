"""Which liquidations in a window were caused by an oracle that disagreed with the real rate?

Usage: ``uv run python scripts/capo_incident.py <rows.json> [out.json]``
Each row is re-built from the tx (trace prices), then every yield-bearing asset in the position is
compared with its exchange rate. A liquidation is *wrongful* when the position was liquidatable at
the oracle price but healthy at the real rate.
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
from liqex.forensics.attribution import explain
from liqex.forensics.capo import check_position
from liqex.forensics.reconstruct import reconstruct
from liqex.ingest.v3_position import read_reserve_registry

USD = 1e8


def analyse(rpc: ArchiveRpc, registry, row: dict) -> dict:
    rc = reconstruct(
        rpc, V3_CORE, row["tx"], user=row["user"], log_index=row.get("log_index"), registry=registry
    )
    ex = explain(rc.pre, rc.event)
    w = ex.waterfall
    reports = check_position(rpc, V3_CORE, rc.pre)
    anomalies = [r for r in reports if r.check.anomalous]
    return {
        "tx": row["tx"],
        "user": row["user"],
        "block": rc.event.block,
        "coll": rc.pre.reserve(rc.event.collateral_asset).symbol,
        "debt": rc.pre.reserve(rc.event.debt_asset).symbol,
        "hf_as_priced": ex.health_factor_before / 1e18,
        "anomalies": [
            {"symbol": r.check.symbol, "role": r.role, "deviation_bps": r.check.deviation_bps}
            for r in anomalies
        ],
        "hf_corrected": (min(r.hf_corrected for r in anomalies) / 1e18) if anomalies else None,
        "wrongful": any(r.wrongful for r in anomalies),
        "repaid_usd": (w.collateral_seized_base - w.bonus_base) / USD,
        "seized_usd": w.collateral_seized_base / USD,
        "bonus_usd": w.bonus_base / USD,
    }


def main(src: str, out: str | None) -> None:
    rows = json.loads(Path(src).read_text())
    rpc = ArchiveRpc()
    registry = read_reserve_registry(rpc, V3_CORE, rows[0]["block"] - 1)
    results = [analyse(rpc, registry, r) for r in rows]
    flagged = [r for r in results if r["anomalies"]]
    wrongful = [r for r in results if r["wrongful"]]
    print(f"{len(results)} liquidations; oracle anomaly in position: {len(flagged)}")
    print(f"wrongful (liquidatable at oracle price, healthy at real rate): {len(wrongful)}")
    for r in sorted(results, key=lambda r: r["block"]):
        a = ",".join(
            f"{x['symbol']}({x['role']}){x['deviation_bps']:+d}bps" for x in r["anomalies"]
        )
        fixed = f"{r['hf_corrected']:.4f}" if r["hf_corrected"] is not None else "-"
        print(
            f"{r['block']} {r['user'][:8]} {r['coll']:>7}/{r['debt']:<5} "
            f"HF {r['hf_as_priced']:.4f} -> {fixed:>7} {'WRONGFUL' if r['wrongful'] else '':8} "
            f"repaid ${r['repaid_usd']:>11,.0f} bonus ${r['bonus_usd']:>9,.0f} {a}"
        )
    print(
        f"wrongful: {len({r['user'] for r in wrongful})} wallets, repaid "
        f"${sum(r['repaid_usd'] for r in wrongful):,.0f}, "
        f"bonus paid ${sum(r['bonus_usd'] for r in wrongful):,.0f}"
    )
    if out:
        Path(out).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
