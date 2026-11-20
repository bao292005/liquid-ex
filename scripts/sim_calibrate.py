"""Hiệu chỉnh prereg §7 (+ baseline §8) trên MỘT đợt, offline, engine nhanh (cổng §6b: HF "KHÔNG ĐẠT, đã giải thích").

Thiết lập "giống thực tế": luật V3, g = 1, p = 0, đường giá THẬT, α = 1. Lưới 48 tổ hợp k × (G+π) × λ.
Chia G và π: prereg không nói -> π = G+π, G = 0 (quy tắc nhận lệnh chỉ phụ thuộc tổng G+π; cách chia chỉ đổi
"lãi liquidator", không đổi N/XB/nợ trả). Impact mặc định: cbBTC không route (Lệch prereg 2026-11-20);
cột phụ cùng tham số chọn nhưng cbBTC theo §4 gốc (không dùng để chọn).

Dùng: uv run python scripts/sim_calibrate.py oct2025   (CHỈ đợt hiệu chỉnh; script từ chối jan2026)
"""

from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim.agents import Liquidator
from liqex.sim.impact_model import NO_ROUTE_PREREG_S4, NO_ROUTE_RESEARCH, UniImpact
from liqex.sim.run_path import path_ratios, run_path
from liqex.sim.snapshot import load_snapshot, status_counts

ROOT = Path(__file__).resolve().parents[1]
GRID_K = (0, 1, 2, 3)
GRID_C = (0.0, 0.5, 2.5, 5.0)  # G + π, USD
GRID_LAM = (0.5, 1.0, 2.0)
TOL = {"n": 0.25, "xb": 0.35, "repaid": 0.30}  # §7 sai số; tỷ lệ user >= 0.75
USER_MIN = 0.75
BASE = 1e8  # cohort base units: 1e-8 USD


def targets(era: str) -> dict:
    rows = [json.loads(x) for x in (ROOT / f"data/cohort_cascade_{era}_final.jsonl").open()]
    return {
        "n_obs": len(rows),
        "xb_obs": sum(r["excess_bonus_base"] for r in rows) / BASE,
        "repaid_obs": sum(r["v3_debt_repaid_base"] for r in rows) / BASE,
        "users_obs": sorted({r["user"].lower() for r in rows}),
    }


def loss(n_sim: int, xb_sim: float, tg: dict) -> float:
    """L = |ln(N_sim/N_obs)| + |ln(XB_sim/XB_obs)|; +inf if N_sim = 0 or XB_sim <= 0 (log undefined)."""
    if n_sim <= 0 or xb_sim <= 0:
        return math.inf
    return abs(math.log(n_sim / tg["n_obs"])) + abs(math.log(xb_sim / tg["xb_obs"]))


def criteria(row: dict, tg: dict) -> dict:
    c = {
        "n": abs(row["n_sim"] / tg["n_obs"] - 1) <= TOL["n"],
        "xb": abs(row["xb_sim"] / tg["xb_obs"] - 1) <= TOL["xb"],
        "repaid": abs(row["repaid_sim"] / tg["repaid_obs"] - 1) <= TOL["repaid"],
        "users": row["user_share"] >= USER_MIN,
    }
    c["all"] = all(c.values())
    return c


def run_one(ctx: dict, k: int, c: float, lam: float | None, model: UniImpact | None) -> dict:
    """One configuration; ``lam`` None = no impact (baseline). π = c, G = 0."""
    batch, price0, ratios, users, tg = ctx["batch"], ctx["price0"], ctx["ratios"], ctx["users"], ctx["tg"]
    imp = None if lam is None else model.for_assets(batch.assets, lam)
    t0 = time.time()
    r = run_path(batch, price0, ratios, near_hf=1.10,
                 liquidator=Liquidator(g=1.0, delay=k, min_profit=c, gas=0.0, impact=imp))  # fmt: skip
    e, xb_i = r.events, r.xb()
    hit = {users[i] for i in np.flatnonzero(r.n_liquidations() > 0)}
    ra = r.refused_by_asset
    by_asset = {batch.assets[j]: {kk: float(v[j]) for kk, v in ra.items()} for j in np.flatnonzero(ra["n"] > 0)}
    row = {
        "k": k, "G": 0.0, "pi": c, "G_plus_pi": c, "lam": lam,
        "n_sim": len(e["pos"]), "xb_sim": float(xb_i.sum()), "repaid_sim": float(e["debt_repaid_usd"].sum()),
        "users_hit": len(hit), "user_share": len(hit & set(tg["users_obs"])) / len(tg["users_obs"]),
        "user_share_snapshot": len(hit) / len(users),
        "xb_neg_share": float((xb_i < 0).mean()), "xb_neg_usd": float(xb_i[xb_i < 0].sum()),
        "n_min": len(r.min_events["pos"]),
        **{k2: float(v) for k2, v in r.impact_totals().items()},
        "refused": int(r.refused.sum()), "refused_min": int(r.min_refused.sum()),
        "hanging_b1_usd": float(r.hanging_debt_usd.sum()), "hanging_b1_n": int((r.hanging_debt_usd > 0).sum()),
        "dust_usd": float(r.dust_debt_usd.sum()), "dust_n": int((r.dust_debt_usd > 0).sum()),
        "bad_debt_usd": float(r.bad_debt().sum()), "liq_profit_usd": float(r.liquidator_profit().sum()),
        "refused_by_asset": by_asset, "seconds": round(time.time() - t0, 1),
    }  # fmt: skip
    row["L"] = loss(row["n_sim"], row["xb_sim"], tg)
    row["criteria"] = criteria(row, tg)
    return row


def _git() -> dict:
    def out(*a: str) -> str:
        return subprocess.run(["git", *a], check=False, cwd=ROOT, capture_output=True, text=True).stdout.strip()

    return {"commit": out("rev-parse", "HEAD"), "dirty_files": out("status", "--porcelain").splitlines()}


def _fmt(r: dict) -> str:
    c = r["criteria"]
    ok = "".join("Y" if c[x] else "." for x in ("n", "xb", "repaid", "users"))
    lam = "-" if r["lam"] is None else r["lam"]
    return (f"k={r['k']} c={r['G_plus_pi']:<4} λ={lam:<4} | N {r['n_sim']:>5} | XB {r['xb_sim'] / 1e6:7.3f}M | "
            f"trả {r['repaid_sim'] / 1e6:7.2f}M | user {r['user_share']:.3f} | L {r['L']:.3f} | {ok} | "
            f"b1 {r['hanging_b1_usd'] / 1e6:.2f}M dust {r['dust_usd'] / 1e3:.1f}k từ chối {r['refused']}")  # fmt: skip


def main(era: str) -> None:
    if era != "oct2025":
        sys.exit("Chỉ hiệu chỉnh trên oct2025 (prereg §7); jan2026 là đợt kiểm định, không chạy ở đây.")
    tg = targets(era)
    snap = ROOT / f"data/sim_snapshots_{era}.json"
    positions = load_snapshot(snap)
    batch, price0 = fv.from_positions(positions)
    ctx = {"batch": batch, "price0": price0, "ratios": path_ratios(pp.load(era), batch.assets),
           "users": [p.user.lower() for p in positions], "tg": tg}  # fmt: skip
    print(f"[{era}] vị thế {batch.n} {status_counts(snap)} | mục tiêu N {tg['n_obs']}, XB ${tg['xb_obs']:,.0f}, "
          f"nợ trả ${tg['repaid_obs']:,.0f}, user {len(tg['users_obs'])}", flush=True)  # fmt: skip
    model = UniImpact(era, no_route=NO_ROUTE_RESEARCH)
    grid = []
    for k, c, lam in itertools.product(GRID_K, GRID_C, GRID_LAM):
        grid.append(run_one(ctx, k, c, lam, model))
        print(_fmt(grid[-1]), flush=True)
    best = min(grid, key=lambda r: r["L"])
    baseline = run_one(ctx, 0, 0.0, None, None)
    s4 = run_one(ctx, best["k"], best["G_plus_pi"], best["lam"], UniImpact(era, no_route=NO_ROUTE_PREREG_S4))
    out = {
        "era": era, "git": _git(), "engine": "fast (sim.run_path), cổng §6b HF: KHÔNG ĐẠT, đã giải thích",
        "setup": {"rules": "V3", "g": 1.0, "p": 0.0, "alpha": 1.0, "price_path": "real", "near_hf": 1.10,
                  "split_G_pi": "prereg không nói -> pi = G+pi, G = 0", "no_route": list(NO_ROUTE_RESEARCH),
                  "user_share_denominator": "user phân biệt trong cohort (snapshot loại 10 user không vị thế/nợ)"},
        "targets": {k: v for k, v in tg.items() if k != "users_obs"} | {"n_users_obs": len(tg["users_obs"])},
        "tolerance": TOL | {"users_min": USER_MIN},
        "grid": grid, "chosen": {"k": best["k"], "G": 0.0, "pi": best["pi"], "lam": best["lam"], "L": best["L"]},
        "calibration_pass": best["criteria"]["all"], "baseline_s8": baseline,
        "chosen_with_cbbtc_s4_original": s4,
    }  # fmt: skip
    dst = ROOT / f"data/sim_calib_{era}.json"
    dst.write_text(json.dumps(out, indent=1, default=float))
    print(f"\nCHỌN: {_fmt(best)}\n  -> hiệu chỉnh {'ĐẠT' if best['criteria']['all'] else 'KHÔNG ĐẠT'}")
    print(f"BASELINE §8: {_fmt(baseline)}\nCHỌN + cbBTC §4 gốc: {_fmt(s4)}\nGhi {dst}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "oct2025")
