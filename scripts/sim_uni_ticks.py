"""Hồ sơ tick Uniswap v3 mỗi 12 bước lưới (1 giờ) cho 11 pool đã chọn (prereg §4, bước 2).

    uv run python scripts/sim_uni_ticks.py [--era oct2025|jan2026]

Mỗi mốc giờ b: vòng 1 = MỘT lệnh Multicall3 ``tickBitmap(word)`` mọi pool (word ±10% quanh tick tại b,
lấy từ ``sim_uni_state_{era}.npz``); vòng 2 = Multicall3 ``ticks(i)`` mọi tick đã khởi tạo trong các word đó
(chia lô ``CHUNK`` lệnh con). eth_call cache SQLite theo (block, calldata) → chạy lại không tốn RPC.
Ghi ``data/sim_uni_ticks_{era}.npz``: marks, pool, cover_lo/hi [M,P], start/stop [M,P] trỏ vào tick/net phẳng.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

from liqex.chain.abi import encode_call
from liqex.sim import uni_state as us

load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
EVERY = 12
CHUNK = 300


def _signed(word: bytes, bits: int) -> int:
    v = int.from_bytes(word, "big") & ((1 << bits) - 1)
    return v - (1 << bits) if v >> (bits - 1) else v


def multicall(rpc, calls: list[tuple[str, str]], block: int) -> list[bytes | None]:
    out: list[bytes | None] = []
    for i in range(0, len(calls), CHUNK):
        raw = rpc.call(us.MULTICALL3, us.encode_aggregate3(calls[i : i + CHUNK]), block)
        out += us.decode_aggregate3(raw)
    return out


def profile_at(rpc, block: int, pools: list[dict], ticks_now: list[int]) -> list[dict]:
    words = [us.bitmap_words(t, us.TICK_SPACING[p["fee"]]) for p, t in zip(pools, ticks_now, strict=True)]
    calls1 = [(p["pool"], encode_call("tickBitmap(int16)", (w,))) for p, ws in zip(pools, words, strict=True) for w in ws]
    res1 = iter(multicall(rpc, calls1, block))
    inits: list[list[int]] = []
    for p, ws in zip(pools, words, strict=True):
        sp = us.TICK_SPACING[p["fee"]]
        inits.append([t for w in ws for t in us.ticks_in_word(w, int.from_bytes(next(res1) or b"\0", "big"), sp)])
    calls2 = [(p["pool"], encode_call("ticks(int24)", (t,))) for p, ts in zip(pools, inits, strict=True) for t in ts]
    res2 = iter(multicall(rpc, calls2, block))
    out = []
    for p, ws, ts in zip(pools, words, inits, strict=True):
        nets = [_signed(next(res2)[32:64], 128) for _ in ts]
        lo, hi = us.word_cover(ws, us.TICK_SPACING[p["fee"]])
        out.append({"ticks": ts, "nets": nets, "lo": lo, "hi": hi})
    return out


def run(era: str) -> None:
    from liqex.chain.rpc import ArchiveRpc

    chosen = list(json.loads((DATA / "sim_uni_chosen.json").read_text())["pairs"].values())
    z = np.load(DATA / f"sim_uni_state_{era}.npz")
    rows = [int(np.where(z["pool"] == c["pool"])[0][0]) for c in chosen]
    idx = np.arange(0, len(z["blocks"]), EVERY)
    rpc = ArchiveRpc()
    t0 = time.monotonic()
    M, P = len(idx), len(chosen)
    cover = np.zeros((2, M, P), dtype=np.int64)
    span = np.zeros((2, M, P), dtype=np.int64)
    flat_t: list[int] = []
    flat_n: list[float] = []
    for m, g in enumerate(idx):
        prof = profile_at(rpc, int(z["blocks"][g]), chosen, [int(z["tick"][r, g]) for r in rows])
        for p, pr in enumerate(prof):
            cover[:, m, p] = pr["lo"], pr["hi"]
            span[0, m, p] = len(flat_t)
            flat_t += pr["ticks"]
            flat_n += [float(x) for x in pr["nets"]]
            span[1, m, p] = len(flat_t)
        if m % 24 == 0:
            print(f"{era} mốc {m + 1}/{M} block {z['blocks'][g]}  {rpc.stats}  {time.monotonic() - t0:.0f}s", flush=True)
    out = DATA / f"sim_uni_ticks_{era}.npz"
    np.savez_compressed(out, marks=z["blocks"][idx], mark_idx=idx, pool=np.array([c["pool"] for c in chosen]),
                        cover_lo=cover[0], cover_hi=cover[1], start=span[0], stop=span[1],
                        tick=np.array(flat_t, dtype=np.int32), net=np.array(flat_n))  # fmt: skip
    print(f"{era}: {M} mốc × {P} pool, {len(flat_t)} tick → {out.name}; RPC {rpc.stats}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--era", choices=("oct2025", "jan2026"), action="append")
    for era in ap.parse_args().era or ["oct2025", "jan2026"]:
        run(era)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
