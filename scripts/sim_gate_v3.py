"""Cổng v3 §5 (docs/prereg-montecarlo-v3.md): ``run_path_v3`` với M = 1 phải trùng ``run_path_v2`` trên oct2025.

v3-a: một loại (d = k, DEX, I = ∞, θ = 0, c = 20) ở 3 tổ hợp v2 (k, G+π, λ) ∈ {(0, 0, 1), (5, 0.5, 2), (10, 5, 0.5)};
dãy sự kiện (block, vị thế, nợ trả, seized, …) của làn luật VÀ làn tối thiểu trùng TỪNG DÒNG; tổng N, XB, nợ trả
lệch ≤ 1e-9 tương đối; tổ hợp k=5 so với ``data/sim_calib_v2_oct2025.json`` (N 605).
v3-b: một loại KHO (I = ∞, θ = 0, c = 20, k = 0) có hook impact λ = 1 → trùng ``run_path_v2`` KHÔNG impact.
Thiết lập như hiệu chỉnh v2 (g = 1, p = 0, sizing + luật bụi BẬT, cbBTC không route, G = 0, π = G+π).

    uv run python scripts/sim_gate_v3.py --era oct2025 [--workers 4] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import sim_calibrate_v2 as c2

from liqex.sim import competition as cp
from liqex.sim import run_path as rp
from liqex.sim.agents import Liquidator
from liqex.sim.impact_model import NO_ROUTE_RESEARCH

DATA = ROOT / "data"
COMBOS_A = ((0, 0.0, 1.0), (5, 0.5, 2.0), (10, 5.0, 0.5))
REL_TOL = 1e-9
_CTX: dict = {}


def _init(limit: int) -> None:
    _CTX.update(c2.load_ctx(limit))


def _run(job: tuple) -> tuple:
    """job = (gate, engine, k, c, lam) → (job, run) ; engine ∈ {v2, v3}."""
    gate, engine, k, c, lam = job
    ctx = _CTX
    imp = c2._model(ctx, NO_ROUTE_RESEARCH).for_assets(ctx["batch"].assets, lam)
    t0 = time.time()
    args = (ctx["batch"], ctx["price0"], ctx["E"], ctx["ratios"])
    if gate == "a":
        liq = Liquidator(g=1.0, delay=k, min_profit=c, gas=0.0, impact=imp)
        types = [cp.LiqType("v2", k, cp.DEX, math.inf, 0.0, 20)]
    else:
        liq = Liquidator(g=1.0, delay=0, min_profit=c, gas=0.0, impact=None if engine == "v2" else imp)
        types = [cp.LiqType("kho", 0, cp.KHO, math.inf, 0.0, 20)]
    if engine == "v2":
        run = rp.run_path_v2(*args, liquidator=liq, with_minimum=True, sizing=True, dust_shrink=True)
    else:
        run = cp.run_path_v3(*args, types=types, liquidator=liq, with_minimum=True, dust_shrink=True)
    return job, run, time.time() - t0


def _rel(a: float, b: float) -> float:
    return abs(a - b) / max(abs(b), 1e-300) if a != b else 0.0


def compare(v2: rp.PathRunV2, v3: cp.PathRunV3) -> dict:
    """Từng dòng sự kiện (luật + tối thiểu) và tổng N, XB, nợ trả."""
    rows = {}
    for lane, e2, e3 in (("rule", v2.events, v3.events), ("min", v2.min_events, v3.min_events)):
        same_n = len(e2["pos"]) == len(e3["pos"])
        diff = {}
        if same_n:
            blk_same = bool((v2.blocks[e2["t"]] == v3.blocks[e3["t"]]).all())
            for key in rp.EVENT_KEYS_V2:
                a, b = e3[key], e2[key]
                if key in rp.INT_KEYS:
                    diff[key] = 0.0 if (a == b).all() else math.inf
                else:
                    with np.errstate(divide="ignore", invalid="ignore"):
                        r = np.where(a == b, 0.0, np.abs(a - b) / np.maximum(np.abs(b), 1e-300))
                    diff[key] = float(r.max()) if r.size else 0.0
            diff["block"] = 0.0 if blk_same else math.inf
        rows[lane] = {"n_v2": len(e2["pos"]), "n_v3": len(e3["pos"]), "max_rel_diff": diff,
                      "identical": same_n and all(v == 0.0 for v in diff.values()),
                      "pass": same_n and all(v <= REL_TOL for v in diff.values())}  # fmt: skip
    tot = {"N": (len(v3.events["pos"]), len(v2.events["pos"])), "XB": (float(v3.xb().sum()), float(v2.xb().sum())),
           "repaid": (float(v3.events["debt_repaid_usd"].sum()), float(v2.events["debt_repaid_usd"].sum()))}  # fmt: skip
    totals = {k: {"v3": a, "v2": b, "rel": _rel(a, b)} for k, (a, b) in tot.items()}
    ok = all(r["pass"] for r in rows.values()) and all(t["rel"] <= REL_TOL for t in totals.values())
    return {"events": rows, "totals": totals, "same_blocks": bool(np.array_equal(v2.blocks, v3.blocks)),
            "pass": ok and bool(np.array_equal(v2.blocks, v3.blocks))}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--era", default=c2.ERA)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args(argv)
    c2.require_era(args.era)
    jobs = [("a", e, *cb) for cb in COMBOS_A for e in ("v2", "v3")] + [("b", e, 0, 0.0, 1.0) for e in ("v2", "v3")]
    runs, secs = {}, {}
    t0 = time.time()
    with mp.get_context("spawn").Pool(max(1, args.workers), _init, (args.limit,)) as pool:
        for job, run, dt in pool.imap_unordered(_run, jobs):
            runs[job], secs[job] = run, round(dt, 1)
            print(f"xong {job}: N {len(run.events['pos'])} | {dt:.0f}s | tổng {time.time() - t0:.0f}s", flush=True)
    rep = {"era": args.era, "limit": args.limit, "rel_tol": REL_TOL, "gate_a": {}, "gate_b": {}}
    for gate, combos in (("a", COMBOS_A), ("b", ((0, 0.0, 1.0),))):
        for k, c, lam in combos:
            r = compare(runs[(gate, "v2", k, c, lam)], runs[(gate, "v3", k, c, lam)])
            r["seconds"] = {"v2": secs[(gate, "v2", k, c, lam)], "v3": secs[(gate, "v3", k, c, lam)]}
            rep[f"gate_{gate}"][c2.key(k, c, lam)] = r
    stored = json.loads((DATA / "sim_calib_v2_oct2025.json").read_text())["grid"][c2.key(5, 0.5, 2.0)]
    a5 = rep["gate_a"][c2.key(5, 0.5, 2.0)]["totals"]
    rep["vs_stored_v2_k5"] = {"n_stored": stored["n_sim"], "n_v3": a5["N"]["v3"],
                              "xb_rel": _rel(a5["XB"]["v3"], stored["xb_sim"]),
                              "repaid_rel": _rel(a5["repaid"]["v3"], stored["repaid_sim"]),
                              "applies": args.limit == 0}  # fmt: skip
    rep["pass_a"] = all(r["pass"] for r in rep["gate_a"].values())
    rep["pass_b"] = all(r["pass"] for r in rep["gate_b"].values())
    if args.limit == 0:
        s = rep["vs_stored_v2_k5"]
        rep["pass_a"] &= s["n_stored"] == s["n_v3"] and s["xb_rel"] <= REL_TOL and s["repaid_rel"] <= REL_TOL
    out = DATA / f"sim_gate_v3_{args.era}{f'_limit{args.limit}' if args.limit else ''}.json"
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=float))
    for g in ("a", "b"):
        for kk, r in rep[f"gate_{g}"].items():
            ev = r["events"]
            print(f"v3-{g} {kk}: N {r['totals']['N']['v3']}/{r['totals']['N']['v2']} | dòng trùng hệt "
                  f"luật {ev['rule']['identical']} tối thiểu {ev['min']['identical']} | "
                  f"rel XB {r['totals']['XB']['rel']:.1e} | {'ĐẠT' if r['pass'] else 'KHÔNG'}")  # fmt: skip
    print(f"so lưu v2 k=5: {rep['vs_stored_v2_k5']}")
    print(f"CỔNG v3-a {'ĐẠT' if rep['pass_a'] else 'KHÔNG ĐẠT'} | v3-b {'ĐẠT' if rep['pass_b'] else 'KHÔNG ĐẠT'} -> {out}")
    return 0 if rep["pass_a"] and rep["pass_b"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
