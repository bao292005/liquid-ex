"""Scan Aave V3 Core ``LiquidationCall`` logs over a block window into a JSON file.

Same row schema as ``data/cascade_liquidations_v3core.json`` (plus ``log_index``).
Usage: ``uv run python scripts/scan_v3_liquidations.py <name> <from_block> <to_block>``
-> ``data/v3core_<name>.json``. dRPC free is pinned because Alchemy free caps getLogs at 10 blocks.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from liqex.chain.logs import fetch_logs
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import LIQUIDATION_CALL_V3_TOPIC, V3_CORE
from liqex.ingest.v3_liquidations import decode_liquidation_call


def main(name: str, lo: int, hi: int) -> None:
    rpc = ArchiveRpc()
    logs = fetch_logs(
        rpc,
        V3_CORE.pool,
        [LIQUIDATION_CALL_V3_TOPIC],
        lo,
        hi,
        chunk=100,
        url=os.environ["FALLBACK_RPC_URL"],
    )
    rows = []
    for log in logs:
        e = decode_liquidation_call(log)
        rows.append(
            {
                "block": e.block,
                "log_index": e.log_index,
                "tx": e.tx_hash,
                "user": e.user.lower(),
                "coll": e.collateral_asset.lower(),
                "debt": e.debt_asset.lower(),
                "d2c": e.debt_to_cover,
                "seized": e.liquidated_collateral_amount,
                "recv": e.receive_a_token,
            }
        )
    out = ROOT / "data" / f"v3core_{name}.json"
    out.write_text(json.dumps(rows))
    print(f"{name}: {len(rows)} liquidations, {len({r['tx'] for r in rows})} tx -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
