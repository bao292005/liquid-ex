"""Scan every live V4 spoke for ``LiquidationCall`` logs since the V4 launch.

dRPC free caps ``eth_getLogs`` at ~100 blocks, so this is ~14k requests; progress is
checkpointed so an interrupted run resumes. Raw logs go to ``data/v4_liquidation_logs.jsonl``.
The end block is pinned to the V4 params snapshot so the run is reproducible.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from liqex.chain.abi import event_topic
from liqex.chain.logs import fetch_logs
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V4_LIQUIDATION_CALL_SIG, V4_SPOKES

START = 24_766_692  # first block on/after 2026-03-30 00:00 UTC
END = 26_170_919  # block of data/v4_params.json
BATCH = 5_000

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "v4_liquidation_logs.jsonl"
CHECKPOINT = DATA / "v4_scan_checkpoint.txt"


def main() -> None:
    rpc = ArchiveRpc()
    fallback = os.environ["FALLBACK_RPC_URL"]
    addresses = [s.spoke for s in V4_SPOKES]
    topic = event_topic(V4_LIQUIDATION_CALL_SIG)

    lo = int(CHECKPOINT.read_text()) if CHECKPOINT.exists() else START
    found = sum(1 for _ in OUT.open()) if OUT.exists() else 0
    started = time.time()
    print(f"resume at {lo:,}; {found} logs so far", flush=True)

    while lo <= END:
        hi = min(lo + BATCH - 1, END)
        logs = fetch_logs(rpc, addresses, [topic], lo, hi, chunk=100, url=fallback)
        with OUT.open("a") as fh:
            for log in logs:
                fh.write(json.dumps(log) + "\n")
        found += len(logs)
        lo = hi + 1
        CHECKPOINT.write_text(str(lo))
        done = (lo - START) / (END - START + 1)
        elapsed = time.time() - started
        print(
            f"block {lo:,}  {done:6.1%}  logs={found}  requests={rpc.stats['rpc_requests']}  "
            f"{elapsed / 60:.1f} min",
            flush=True,
        )

    print("done", flush=True)


if __name__ == "__main__":
    sys.exit(main())
