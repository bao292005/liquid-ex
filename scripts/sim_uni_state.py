"""Trạng thái pool Uniswap v3 trên lưới giá (prereg §4, bước 1).

    uv run python scripts/sim_uni_state.py            # RPC trạng thái đầu (cache) + chọn pool + chuỗi trạng thái

1. ``data/sim_uni_init.json``: ``slot0()`` + ``liquidity()`` của 44 pool tại block đầu mỗi đợt (≤ 176 eth_call;
   pool đã có trong file thì không gọi lại). Không có code / sqrtPrice = 0 / liquidity = 0 → đánh dấu, bỏ.
2. ``data/sim_uni_chosen.json``: mỗi cặp chọn pool có liquidity in-range lớn nhất tại block đầu đợt 10/2025.
3. ``data/sim_uni_state_{oct2025,jan2026}.npz``: mọi pool hợp lệ của đợt × mọi điểm lưới.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

from liqex.ingest import price_path
from liqex.sim import uni_state

load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
POOLS_FILE = DATA / "sim_uni_pools.json"
SWAPS_FILE = DATA / "sim_uni_swaps.csv"
INIT_FILE = DATA / "sim_uni_init.json"
CHOSEN_FILE = DATA / "sim_uni_chosen.json"
ERAS = ("oct2025", "jan2026")
SLOT0 = "0x3850c7bd"  # slot0()
LIQUIDITY = "0x1a686502"  # liquidity()


def _int(word: bytes, bits: int, signed: bool = False) -> int:
    v = int.from_bytes(word, "big") & ((1 << bits) - 1)
    return v - (1 << bits) if signed and v >> (bits - 1) else v


def read_init(rpc, pool: str, block: int) -> dict:
    raw = rpc.call(pool, SLOT0, block)
    if len(raw) < 64:
        return {"status": "no_code"}
    sp, tick = _int(raw[:32], 160), _int(raw[32:64], 24, signed=True)
    liq = _int(rpc.call(pool, LIQUIDITY, block)[:32], 128)
    status = "uninitialized" if sp == 0 else ("no_liquidity" if liq == 0 else "ok")
    return {"status": status, "sqrt_price_x96": str(sp), "liquidity": str(liq), "tick": tick}


def ensure_init(pools: list[dict]) -> dict:
    init = json.loads(INIT_FILE.read_text()) if INIT_FILE.exists() else {}
    todo = [(e, p["pool"]) for e in ERAS for p in pools if p["pool"] not in init.get(e, {}).get("pools", {})]
    if todo:
        from liqex.chain.rpc import ArchiveRpc

        rpc = ArchiveRpc()
        for era, pool in todo:
            block = price_path.SCENARIOS[era][0]
            rec = init.setdefault(era, {"block": block, "pools": {}})
            rec["pools"][pool] = read_init(rpc, pool, block)
            INIT_FILE.write_text(json.dumps(init, indent=1))
        print(f"RPC: {rpc.stats}")
    else:
        print("RPC: 0 (đủ cache trong sim_uni_init.json)")
    return init


def choose(pools: list[dict], init: dict) -> dict:
    ok = init["oct2025"]["pools"]
    out = {}
    for p in pools:
        r = ok[p["pool"]]
        if r["status"] != "ok":
            continue
        best = out.get(p["pair"])
        if best is None or int(r["liquidity"]) > int(best["liquidity_oct_start"]):
            out[p["pair"]] = {**p, "liquidity_oct_start": r["liquidity"]}
    return {"rule": "§4: liquidity in-range lớn nhất tại block đầu đợt 10/2025",
            "block": init["oct2025"]["block"], "pairs": out}  # fmt: skip


def build_era(era: str, pools: list[dict], init: dict, swaps: dict) -> Path:
    path = price_path.load(era)
    grid = np.array(path.blocks, dtype=np.int64)
    start = path.start
    keep = [p for p in pools if init[era]["pools"][p["pool"]]["status"] == "ok"]
    cols: dict[str, list] = {k: [] for k in ("sqrt_price_x96", "liquidity", "tick", "age", "from_init")}
    for p in keep:
        r = init[era]["pools"][p["pool"]]
        s = swaps.get(p["pool"].lower())
        if s is not None:
            m = (s.blocks >= start) & (s.blocks <= path.end)
            s = uni_state.PoolSwaps(s.blocks[m], s.sqrt_price_x96[m], s.liquidity[m], s.tick[m])
        st = uni_state.state_series(
            s, uni_state.InitState(int(r["sqrt_price_x96"]), int(r["liquidity"]), r["tick"]), grid, start
        )
        for k, col in cols.items():
            col.append(st[k])
    out = DATA / f"sim_uni_state_{era}.npz"
    np.savez_compressed(
        out, blocks=grid, pool=np.array([p["pool"] for p in keep]), pair=np.array([p["pair"] for p in keep]),
        fee=np.array([p["fee"] for p in keep]), decimals0=np.array([p["decimals0"] for p in keep]),
        decimals1=np.array([p["decimals1"] for p in keep]), **{k: np.vstack(v) for k, v in cols.items()},
    )  # fmt: skip
    print(f"{era}: {len(keep)}/{len(pools)} pool hợp lệ × {len(grid)} điểm lưới → {out.name}")
    return out


def main() -> int:
    pools = json.loads(POOLS_FILE.read_text())["pools"]
    init = ensure_init(pools)
    for era in ERAS:
        bad = {k: v["status"] for k, v in init[era]["pools"].items() if v["status"] != "ok"}
        print(f"{era} block {init[era]['block']}: bỏ {len(bad)} pool {sorted(set(bad.values()))}")
    chosen = choose(pools, init)
    CHOSEN_FILE.write_text(json.dumps(chosen, indent=1))
    print(f"Chọn {len(chosen['pairs'])} cặp → {CHOSEN_FILE.name}")
    swaps = uni_state.load_swaps_csv(SWAPS_FILE)
    for era in ERAS:
        build_era(era, pools, init, swaps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
