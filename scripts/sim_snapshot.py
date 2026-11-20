"""Dựng snapshot vị thế thật cho mô phỏng Monte Carlo (prereg §2).

Mỗi user phân biệt của cohort được đọc bằng ``read_position`` tại block đầu đường giá, lưu ra
``data/sim_snapshots_{era}.json`` (pilot: ``--limit N`` -> ``*_pilot.json``). Ghi checkpoint
định kỳ và tiếp tục được: chạy lại cùng lệnh sẽ bỏ qua user đã có trong file (cache eth_call
SQLite của ArchiveRpc cũng giữ mọi lệnh đã gọi). Giới hạn tốc độ: ``--rate`` request/giây.

Usage: ``uv run python scripts/sim_snapshot.py --era oct2025 --limit 10``
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from dotenv import load_dotenv

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.ingest.v3_position import read_position, read_reserve_registry
from liqex.sim.snapshot import classify, position_to_dict, status_counts

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
ERAS = {
    "oct2025": ("cohort_cascade_oct2025_final.jsonl", 23_536_461),
    "jan2026": ("cohort_cascade_jan2026_final.jsonl", 24_351_128),
}


def distinct_users(cohort: Path) -> list[str]:
    seen: dict[str, None] = {}
    for line in cohort.read_text().splitlines():
        if line.strip():
            seen.setdefault(json.loads(line)["user"].lower(), None)
    return list(seen)


def throttle(rpc: ArchiveRpc, rate: float) -> None:
    """Giãn cách tối thiểu 1/rate giây giữa các request thật (cache hit không bị chậm)."""
    original, state = rpc.request, {"last": 0.0}

    def slow(*args, **kwargs):
        wait = state["last"] + 1.0 / rate - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return original(*args, **kwargs)
        finally:
            state["last"] = time.monotonic()

    rpc.request = slow  # type: ignore[method-assign]


def save(path: Path, meta: dict, users: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"meta": meta, "users": users}))
    tmp.replace(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--era", choices=ERAS, required=True)
    ap.add_argument("--limit", type=int, default=0, help="pilot: chỉ N user (mẫu có seed)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--rate", type=float, default=8.0, help="request/giây tối đa")
    ap.add_argument("--save-every", type=int, default=25)
    args = ap.parse_args()

    cohort_name, block = ERAS[args.era]
    users = distinct_users(DATA / cohort_name)
    n_total = len(users)
    if args.limit:
        users = random.Random(args.seed).sample(users, min(args.limit, n_total))
    out = DATA / f"sim_snapshots_{args.era}{'_pilot' if args.limit else ''}.json"

    price_path = DATA / "price_paths" / f"{args.era}.json"
    priced = {a.lower() for a in json.loads(price_path.read_text())["assets"]}

    rpc = ArchiveRpc()
    throttle(rpc, args.rate)
    t0 = time.monotonic()
    registry = read_reserve_registry(rpc, V3_CORE, block)
    ts = rpc.get_block_timestamp(block)
    reg_cost = {"rpc_requests": rpc.stats["rpc_requests"], "seconds": time.monotonic() - t0}
    meta = {
        "era": args.era, "block": block, "timestamp": ts, "market": V3_CORE.name,
        "cohort": cohort_name, "cohort_distinct_users": n_total, "price_paths": price_path.name,
        "n_priced_assets": len(priced), "registry_size": len(registry),
        "missing_price_limit": 0.05, "seed": args.seed, "registry_cost": reg_cost,
    }  # fmt: skip

    done: dict = json.loads(out.read_text())["users"] if out.exists() else {}
    todo = [u for u in users if u not in done or done[u]["status"] == "error"]  # thử lại user lỗi
    print(f"{args.era}: {len(users)} user ({len(done)} đã có), block {block}, ghi {out.name}")

    for i, user in enumerate(todo, 1):
        r0, c0, t1 = rpc.stats["rpc_requests"], rpc.stats["calls"], time.monotonic()
        rec: dict = {}
        try:
            pos = read_position(rpc, V3_CORE, registry, user, block)
            status, frac, gone = classify(pos, priced)
            rec = {"status": status, "missing_value_frac": frac, "missing_symbols": gone,
                   "position": position_to_dict(pos)}  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - lỗi là dữ liệu: ghi lại, đi tiếp
            rec = {"status": "error", "error": f"{type(exc).__name__}: {exc}", "position": None}
        rec["cost"] = {"rpc_requests": rpc.stats["rpc_requests"] - r0,
                       "calls": rpc.stats["calls"] - c0,
                       "seconds": round(time.monotonic() - t1, 3)}  # fmt: skip
        done[user] = rec
        print(f"[{i}/{len(todo)}] {user[:10]} {rec['status']} {rec['cost']}", flush=True)
        if i % args.save_every == 0:
            save(out, meta, done)
    save(out, meta, done)
    print("tổng:", status_counts(out), "| rpc stats:", rpc.stats,
          f"| {time.monotonic() - t0:.1f}s")  # fmt: skip


if __name__ == "__main__":
    main()
