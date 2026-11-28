"""Hiệu chỉnh v3 §4 (docs/prereg-montecarlo-v3.md) trên oct2025, offline: lưới A 12 tổ hợp (G+π) × λ.

Thiết lập như v2 (luật V3, g = 1, p = 0, α = 1, đường giá SỰ KIỆN thật, tự thu nhỏ + luật bụi BẬT, BlockUniImpact cửa
sổ 25 block, cbBTC không route, G = 0, π = G+π) nhưng liquidator đại diện thay bằng M = 8 loại cạnh tranh §2 với tham số
§3 lấy từ ``data/sim_liquidators_oct2025.json`` (nửa A, R1; d làm tròn LÊN, θ > 1 giữ – Làm rõ v3). Kiểm sha256 cả
"CHỐT v2" (18 file) và "CHỐT v3" (4 file). ĐẠT = tổ hợp chọn đạt 4 mục tiêu §7 v1 VÀ L < 0.425 (baseline §8 v2).
R1: nửa B chỉ BÁO CÁO (kiểm ngoài mẫu), không là điều kiện ĐẠT. Cổng §6 v2: "KHÔNG ĐẠT, đã giải thích".

Kết quả từng tổ hợp ghi ngay vào ``data/sim_calib_v3_oct2025.json``; chạy lại sẽ tiếp từ chỗ dừng.

    uv run python scripts/sim_calibrate_v3.py --era oct2025 --workers 4      # bản đầy đủ (ĐÚNG MỘT LẦN, §6)
    uv run python scripts/sim_calibrate_v3.py --era oct2025 --smoke          # thử: 2 tổ hợp, 40 vị thế, file riêng
"""

from __future__ import annotations

import argparse
import itertools
import json
import multiprocessing as mp
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import sim_calibrate as v1
import sim_calibrate_v2 as c2

from liqex.sim import competition as cp
from liqex.sim.agents import Liquidator
from liqex.sim.impact_model import NO_ROUTE_PREREG_S4, NO_ROUTE_RESEARCH

DATA = ROOT / "data"
PREREG = ROOT / "docs/prereg-montecarlo-v3.md"
ERA = c2.ERA
LIQ_JSON = DATA / "sim_liquidators_oct2025.json"
GRID_C = (0.0, 0.5, 2.5, 5.0)  # G + π, USD
GRID_LAM = (0.5, 1.0, 2.0)
N_SHA_V3 = 4
BASELINE_L = 0.425  # §8 v2 oct (prereg v3 §1, §4: không chạy lại)
SMOKE_COMBOS = ((0.0, 1.0), (2.5, 0.5))
SMOKE_LIMIT = 40
GATE_LABEL = c2.GATE_LABEL


def grid() -> list[tuple[float, float]]:
    return list(itertools.product(GRID_C, GRID_LAM))


def key(c: float, lam: float) -> str:
    return f"c={c}|lam={lam}"


def choose(rows: list[dict]) -> dict:
    """§4: L nhỏ nhất; đồng hạng G+π nhỏ hơn, rồi |λ − 1| nhỏ hơn (λ = 0.5 thắng 2)."""
    return min(rows, key=lambda r: (r["L"], r["G_plus_pi"], abs(r["lam"] - 1.0)))


def passed(row: dict) -> bool:
    return bool(row["criteria"]["all"]) and row["L"] < BASELINE_L


# ---------------------------------------------------------------------------- sha256: CHỐT v2 + CHỐT v3
def prereg_sha_v3(prereg: Path = PREREG) -> dict[str, str]:
    text = prereg.read_text()
    block = text[text.index("## CHỐT v3"):].split("```")[1]
    out = {}
    for line in block.strip().splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})\s+(\S+)", line.strip())
        if not m:
            raise ValueError(f"dòng sha không hợp lệ: {line!r}")
        out[m.group(2)] = m.group(1)
    return out


def check_sha_all(root: Path = ROOT) -> dict:
    v2 = c2.check_sha(root=root)
    want = prereg_sha_v3()
    bad = [] if len(want) == N_SHA_V3 else [("<prereg v3>", f"có {len(want)} dòng sha, cần {N_SHA_V3}")]
    for rel, h in want.items():
        p = root / rel
        if not p.exists():
            bad.append((rel, "thiếu file"))
        elif (got := c2.sha256(p)) != h:
            bad.append((rel, f"sha {got[:12]}… ≠ prereg v3 {h[:12]}…"))
    return {"ok": v2["ok"] and not bad, "n_v2": v2["n"], "n_v3": len(want), "mismatch": v2["mismatch"] + bad}


# ---------------------------------------------------------------------------- ngữ cảnh
_CTX: dict = {}


def load_ctx(limit: int = 0) -> dict:
    ctx = c2.load_ctx(limit)
    d = json.loads(LIQ_JSON.read_text())
    ctx["types"] = cp.load_types(LIQ_JSON)
    ctx["users_B"] = {u.lower() for u in d["users_B"]}
    ctx["tg_B"] = targets_half(ctx["users_B"])
    return ctx


def targets_half(users: set[str]) -> dict:
    """Mục tiêu thật trên một nửa R1 (cùng cách tính ``v1.targets``)."""
    rows = [json.loads(x) for x in (ROOT / f"data/cohort_cascade_{ERA}_final.jsonl").open()]
    rows = [r for r in rows if r["user"].lower() in users]
    return {"n_obs": len(rows), "xb_obs": sum(r["excess_bonus_base"] for r in rows) / v1.BASE,
            "repaid_obs": sum(r["v3_debt_repaid_base"] for r in rows) / v1.BASE,
            "users_obs": sorted({r["user"].lower() for r in rows})}  # fmt: skip


def _init_worker(limit: int) -> None:
    _CTX.update(load_ctx(limit))


# ---------------------------------------------------------------------------- một tổ hợp
def half_b(r: cp.PathRunV3, ctx: dict) -> dict:
    """R1 (chỉ báo cáo): N, XB, nợ trả, user trúng của vị thế nửa B so với thật nửa B, sai số §7 v1."""
    users, tg = ctx["users"], ctx["tg_B"]
    inb = np.array([u in ctx["users_B"] for u in users], dtype=bool)
    e = r.events
    ev_b = inb[e["pos"]] if len(e["pos"]) else np.zeros(0, dtype=bool)
    hit = {users[i] for i in np.flatnonzero((r.n_liquidations() > 0) & inb)}
    obs = set(tg["users_obs"])
    row = {"n_positions_B": int(inb.sum()), "n_sim": int(ev_b.sum()), "xb_sim": float(r.xb()[inb].sum()),
           "repaid_sim": float(e["debt_repaid_usd"][ev_b].sum()), "users_hit": len(hit),
           "user_share": len(hit & obs) / len(obs) if obs else 0.0,
           "targets": {k: v for k, v in tg.items() if k != "users_obs"} | {"n_users_obs": len(obs)}}  # fmt: skip
    row["L"] = c2.loss(row["n_sim"], row["xb_sim"], tg)
    row["criteria"] = c2.criteria(row, tg)
    return row


def _by_route(r: cp.PathRunV3, ctx: dict) -> dict:
    e, types, users = r.events, ctx["types"], ctx["users"]
    kho = np.array([t.kho for t in types], dtype=bool)
    out = {}
    for name, m in (("DEX", ~kho[e["type"]]), ("KHO", kho[e["type"]])):
        hit = {users[i] for i in np.unique(e["pos"][m])}
        out[name] = {"n": int(m.sum()), "users_hit": len(hit),
                     "user_share": len(hit & set(ctx["tg"]["users_obs"])) / len(ctx["tg"]["users_obs"])}  # fmt: skip
    return out


def run_combo(c: float, lam: float, no_route: tuple[str, ...] = NO_ROUTE_RESEARCH, ctx: dict | None = None) -> dict:
    """Một tổ hợp: ``run_path_v3`` với 8 loại §3, π = c, G = 0, impact λ (loại DEX), có đường tối thiểu."""
    ctx = ctx or _CTX
    batch, users, tg, types = ctx["batch"], ctx["users"], ctx["tg"], ctx["types"]
    t0 = time.time()
    imp = c2._model(ctx, tuple(no_route)).for_assets(batch.assets, lam)
    liq = Liquidator(g=1.0, delay=0, min_profit=c, gas=0.0, impact=imp)
    r = cp.run_path_v3(batch, ctx["price0"], ctx["E"], ctx["ratios"], types=types, liquidator=liq,
                       with_minimum=True, dust_shrink=True)  # fmt: skip
    e, xb_i = r.events, r.xb()
    hit = {users[i] for i in np.flatnonzero(r.n_liquidations() > 0)}
    ra = r.refused_by_asset
    by_asset = {batch.assets[j]: {kk: float(v[j]) for kk, v in ra.items()} for j in np.flatnonzero(ra["n"] > 0)}
    b2_usd, b2_n = c2._b2(r, ctx)
    pairs, rep = r.same_block_repeats()
    by_type = {t.name: {"n": int((e["type"] == j).sum()),
                        "prio_fee_usd": float(e["prio_fee_usd"][e["type"] == j].sum()),
                        "net_profit_usd": float(e["net_profit_usd"][e["type"] == j].sum())}
               for j, t in enumerate(types)}  # fmt: skip
    row = {
        "G": 0.0, "pi": c, "G_plus_pi": c, "lam": lam, "no_route": list(no_route),
        "n_sim": len(e["pos"]), "xb_sim": float(xb_i.sum()), "repaid_sim": float(e["debt_repaid_usd"].sum()),
        **c2._share(hit, ctx),
        "xb_neg_share": float((xb_i < 0).mean()), "xb_neg_usd": float(xb_i[xb_i < 0].sum()),
        "n_min": len(r.min_events["pos"]), "sizing": c2._xfrac(e["x_frac"]),
        "type_share": r.type_share(), "by_type": by_type, "users_by_route": _by_route(r, ctx),
        "same_block_pairs": pairs, "same_block_repeats": rep,
        "prio_fee_usd": float(e["prio_fee_usd"].sum()), "gross_profit_usd": float(e["profit_usd"].sum()),
        "net_profit_usd": float(e["net_profit_usd"].sum()), "kho_cap_limited": int(r.cap_limited),
        **{k2: float(v) for k2, v in r.impact_totals().items()},
        "refused": int(r.refused.sum()), "refused_min": int(r.min_refused.sum()),
        "hanging_b1_usd": float(r.hanging_debt_usd.sum()), "hanging_b1_n": int((r.hanging_debt_usd > 0).sum()),
        "hanging_b2_usd": b2_usd, "hanging_b2_n": b2_n,
        "dust_usd": float(r.dust_debt_usd.sum()), "dust_n": int((r.dust_debt_usd > 0).sum()),
        "bad_debt_usd": float(r.bad_debt().sum()), "n_points": len(r.blocks),
        "refused_by_asset": by_asset, "seconds": round(time.time() - t0, 1),
    }  # fmt: skip
    row["L"] = c2.loss(row["n_sim"], row["xb_sim"], tg)
    row["criteria"] = c2.criteria(row, tg)
    row["pass_with_baseline"] = passed(row)
    row["R1_half_B"] = half_b(r, ctx)
    return row


def _job(args: tuple) -> dict:
    return run_combo(*args)


# ---------------------------------------------------------------------------- lưu, in, main
def out_path(smoke: bool) -> Path:
    return DATA / ("sim_calib_v3_smoke.json" if smoke else f"sim_calib_v3_{ERA}.json")


def fmt(r: dict) -> str:
    c = r["criteria"]
    ok = "".join("Y" if c[x] else "." for x in ("n", "xb", "repaid", "users"))
    b = r["R1_half_B"]
    return (f"c={r['G_plus_pi']:<4} λ={r['lam']:<4}| N {r['n_sim']:>5} | XB {r['xb_sim'] / 1e6:7.3f}M | "
            f"trả {r['repaid_sim'] / 1e6:7.2f}M | user {r['user_share']:.3f} | L {r['L']:.3f} | {ok} | "
            f"lặp {r['same_block_repeats']} phí {r['prio_fee_usd'] / 1e6:.3f}M | B: N {b['n_sim']}/{b['targets']['n_obs']}"
            f" L {b['L']:.3f} | {r['seconds']}s")  # fmt: skip


def finish(st: dict, ctx: dict) -> None:
    rows = list(st["grid"].values())
    best = choose(rows)
    st["chosen"] = {f: best[f] for f in ("G", "pi", "G_plus_pi", "lam", "L")}
    st["chosen_criteria"] = best["criteria"]
    st["calibration_pass"] = passed(best)
    if "chosen_with_cbbtc_s4_original" not in st:
        st["chosen_with_cbbtc_s4_original"] = run_combo(best["pi"], best["lam"], NO_ROUTE_PREREG_S4, ctx)
    print(f"\n== Bảng {len(rows)} tổ hợp (user /{len(ctx['tg']['users_obs'])} cohort, {len(ctx['users'])} snapshot) ==")
    for r in sorted(rows, key=lambda r: (r["G_plus_pi"], r["lam"])):
        print(fmt(r))
    print(f"\nCHỌN: {fmt(best)}\n  thị phần: {best['type_share']}")
    print(f"  -> hiệu chỉnh v3 {'ĐẠT' if st['calibration_pass'] else 'KHÔNG ĐẠT'} (4 tiêu chí VÀ L < {BASELINE_L}); "
          f"{GATE_LABEL}")  # fmt: skip
    print(f"CHỌN + cbBTC §4 gốc: {fmt(st['chosen_with_cbbtc_s4_original'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--era", default=ERA)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--smoke", action="store_true", help=f"{len(SMOKE_COMBOS)} tổ hợp, {SMOKE_LIMIT} vị thế, file riêng")
    args = ap.parse_args(argv)
    if args.era != ERA:
        raise SystemExit(f"Từ chối: hiệu chỉnh v3 chỉ chạy trên {ERA} (prereg v3 §4, §6); {args.era} không chạy ở đây.")
    sha = check_sha_all()
    if not sha["ok"]:
        for f, why in sha["mismatch"]:
            print(f"SHA LỆCH: {f}: {why}", file=sys.stderr)
        raise SystemExit("Dữ liệu đầu vào không khớp 'CHỐT v2'/'CHỐT v3' của prereg – dừng, không chạy.")
    print(f"sha256: {sha['n_v2']}/{c2.N_SHA} (CHỐT v2) + {sha['n_v3']}/{N_SHA_V3} (CHỐT v3) file khớp", flush=True)
    limit = SMOKE_LIMIT if args.smoke else 0
    combos = list(SMOKE_COMBOS) if args.smoke else grid()
    ctx = load_ctx(limit)
    c2.check_targets(ctx["tg"])
    dst = out_path(args.smoke)
    header = {
        "era": ERA, "smoke": args.smoke, "limit": limit, "combos": [list(c) for c in combos],
        "note": "SMOKE – thử script, KHÔNG phải kết quả" if args.smoke else "hiệu chỉnh v3 §4 (một lần, §6)",
        "git": v1._git(), "sha256_ok": True, "sha256_n": {"v2": sha["n_v2"], "v3": sha["n_v3"]},
        "gate_label": GATE_LABEL, "baseline_L_s8_v2": BASELINE_L,
        "setup": {"rules": "V3", "g": 1.0, "p": 0.0, "alpha": 1.0, "price_path": "event (sim_event_path_oct2025.npz)",
                  "types": [t.__dict__ for t in ctx["types"]], "types_source": str(LIQ_JSON.relative_to(ROOT)),
                  "sizing": "x*_j = max{x ≤ X_j : (1−θ_j)·π(x) ≥ π} (sizing v2)", "dust_shrink": True,
                  "window_blocks": 25, "max_calls_per_position_block": 20, "split_G_pi": "G = 0, π = G+π",
                  "no_route": list(NO_ROUTE_RESEARCH), "tie_break": "L, rồi G+π nhỏ, rồi |λ−1| nhỏ",
                  "pass_rule": f"4 tiêu chí §7 v1 VÀ L < {BASELINE_L}; R1 nửa B chỉ báo cáo",
                  "n_positions": ctx["batch"].n, "n_event_blocks": len(ctx["E"])},
        "targets": {k: v for k, v in ctx["tg"].items() if k != "users_obs"} | {"n_users_obs": len(ctx["tg"]["users_obs"])},
        "tolerance": c2.TOL | {"users_min": c2.USER_MIN},
    }  # fmt: skip
    st = c2.load_state(dst, header)
    print(f"[{ERA}] {ctx['batch'].n} vị thế, |E| = {len(ctx['E'])}, M = {len(ctx['types'])}; đã có "
          f"{len(st['grid'])}/{len(combos)} tổ hợp -> {dst.relative_to(ROOT)}", flush=True)  # fmt: skip
    todo = [c for c in combos if key(*c) not in st["grid"]]
    t0 = time.time()
    with mp.get_context("spawn").Pool(max(1, args.workers), _init_worker, (limit,)) as pool:
        for i, row in enumerate(pool.imap_unordered(_job, todo), 1):
            st["grid"][key(row["G_plus_pi"], row["lam"])] = row
            c2.save(dst, st)
            el = time.time() - t0
            print(f"[{len(st['grid'])}/{len(combos)}] {fmt(row)} | {el:.0f}s, còn ~{el / i * (len(todo) - i):.0f}s",
                  flush=True)  # fmt: skip
    finish(st, ctx)
    st["seconds_last_session"] = round(time.time() - t0, 1)
    c2.save(dst, st)
    print(f"Ghi {dst.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
