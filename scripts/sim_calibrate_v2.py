"""Hiệu chỉnh v2 §5 (docs/prereg-montecarlo-v2.md) trên oct2025, offline: lưới 60 tổ hợp k × (G+π) × λ.

Thiết lập: luật V3, g=1, p=0, α=1, đường giá SỰ KIỆN thật (``data/sim_event_path_oct2025.npz``), lệnh tự thu
nhỏ + luật bụi BẬT (§2), impact ``BlockUniImpact`` (cửa sổ phục hồi 25 block), cbBTC không route; G=0, π=G+π.
Baseline §8 v2 = ``stress.run_v3`` (engine wei) trên CÙNG dãy block E; XB của nó = bonus wei − bonus đường tối
thiểu (engine wei không có đường tối thiểu → lấy làn tối thiểu của ``run_path_v2`` không impact, k=0). Kèm
baseline v1 lưới 25 block (đọc ``data/sim_calib_oct2025.json``) chỉ để tham khảo. Cổng §6 v2: "KHÔNG ĐẠT, đã giải
thích" – mọi kết quả mang nhãn này.

Kết quả từng tổ hợp ghi ngay khi xong vào ``data/sim_calib_v2_oct2025.json``; chạy lại sẽ tiếp từ chỗ dừng.

    uv run python scripts/sim_calibrate_v2.py --era oct2025 --workers 4      # bản đầy đủ (ĐÚNG MỘT LẦN, §7)
    uv run python scripts/sim_calibrate_v2.py --era oct2025 --smoke          # thử: 2 tổ hợp, 40 vị thế, file riêng
"""

from __future__ import annotations

import argparse
import hashlib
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
import sim_gate as g1
import sim_gate_v2 as g2

from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim.agents import Liquidator
from liqex.sim.impact_model import NO_ROUTE_PREREG_S4, NO_ROUTE_RESEARCH, BlockUniImpact
from liqex.sim.snapshot import load_snapshot

DATA = ROOT / "data"
PREREG = ROOT / "docs/prereg-montecarlo-v2.md"
ERA = "oct2025"
GRID_K = (0, 1, 2, 5, 10)  # block
GRID_C = (0.0, 0.5, 2.5, 5.0)  # G + π, USD
GRID_LAM = (0.5, 1.0, 2.0)
TOL, USER_MIN = v1.TOL, v1.USER_MIN
N_SHA = 18
PREREG_TARGETS = {"n_obs": 916, "xb_obs_M": 3.88, "repaid_obs_M": 122.3}  # §1 v2 = §7 v1
SMOKE_COMBOS = ((0, 0.0, 1.0), (2, 2.5, 0.5))
SMOKE_LIMIT = 40
GATE_LABEL = "cổng §6 v2 (và §6b v1): KHÔNG ĐẠT, đã giải thích"


def grid() -> list[tuple[int, float, float]]:
    return list(itertools.product(GRID_K, GRID_C, GRID_LAM))


def key(k: int, c: float, lam: float | None) -> str:
    return f"k={k}|c={c}|lam={lam}"


# ---------------------------------------------------------------------------- kiểm sha256 (mục "CHỐT v2")
def prereg_sha(prereg: Path = PREREG) -> dict[str, str]:
    """{đường dẫn tương đối: sha256} trong khối mã ngay sau tiêu đề ``## CHỐT v2``."""
    text = prereg.read_text()
    i = text.index("## CHỐT v2")
    block = text[i:].split("```")[1]
    out = {}
    for line in block.strip().splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})\s+(\S+)", line.strip())
        if not m:
            raise ValueError(f"dòng sha không hợp lệ: {line!r}")
        out[m.group(2)] = m.group(1)
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sha(prereg: Path = PREREG, root: Path = ROOT, n_expected: int = N_SHA) -> dict:
    """Kiểm sha256 mọi file trong "CHỐT v2". Trả {"ok", "n", "mismatch": [(file, lý do)]}."""
    want = prereg_sha(prereg)
    bad = []
    if len(want) != n_expected:
        bad.append(("<prereg>", f"có {len(want)} dòng sha, cần {n_expected}"))
    for rel, h in want.items():
        p = root / rel
        if not p.exists():
            bad.append((rel, "thiếu file"))
        elif (got := sha256(p)) != h:
            bad.append((rel, f"sha {got[:12]}… ≠ prereg {h[:12]}…"))
    return {"ok": not bad, "n": len(want), "mismatch": bad}


def require_era(era: str) -> None:
    if era != ERA:
        raise SystemExit(f"Từ chối: hiệu chỉnh v2 chỉ chạy trên {ERA} (prereg v2 §5); {era} không chạy ở đây.")


# ---------------------------------------------------------------------------- mục tiêu, L, chọn tổ hợp
def check_targets(tg: dict) -> None:
    got = {"n_obs": tg["n_obs"], "xb_obs_M": round(tg["xb_obs"] / 1e6, 2),
           "repaid_obs_M": round(tg["repaid_obs"] / 1e6, 1)}  # fmt: skip
    if got != PREREG_TARGETS:
        raise SystemExit(f"Mục tiêu đọc từ cohort {got} ≠ prereg {PREREG_TARGETS}; dừng.")


loss, criteria = v1.loss, v1.criteria


def choose(rows: list[dict]) -> dict:
    """L nhỏ nhất; đồng hạng: k nhỏ hơn → G+π nhỏ hơn → λ gần 1 (|λ − 1| nhỏ hơn)."""
    return min(rows, key=lambda r: (r["L"], r["k"], r["G_plus_pi"], abs(r["lam"] - 1.0)))


# ---------------------------------------------------------------------------- ngữ cảnh (mỗi tiến trình nạp 1 lần)
_CTX: dict = {}


def load_ctx(limit: int = 0) -> dict:
    path, E = g2.event_path(ERA)
    positions = load_snapshot(g1.snapshot_path(ERA))
    if limit:
        positions = positions[:limit]
    batch, price0 = fv.from_positions(positions)
    return {"path": path, "E": E, "positions": positions, "batch": batch, "price0": price0,
            "ratios": rp.path_ratios(path, batch.assets), "users": [p.user.lower() for p in positions],
            "tg": v1.targets(ERA), "models": {}}  # fmt: skip


def _init_worker(limit: int) -> None:
    _CTX.update(load_ctx(limit))


def _model(ctx: dict, no_route: tuple[str, ...]) -> BlockUniImpact:
    if no_route not in ctx["models"]:
        E = ctx["E"]
        ctx["models"][no_route] = BlockUniImpact(ERA, int(E[0]), int(E[-1]), no_route=no_route)
    return ctx["models"][no_route]


def _share(hit: set[str], ctx: dict) -> dict:
    obs = set(ctx["tg"]["users_obs"])
    return {"users_hit": len(hit), "user_share": len(hit & obs) / len(obs),
            "user_share_snapshot": len(hit) / len(ctx["users"])}  # fmt: skip


def _xfrac(x: np.ndarray) -> dict:
    if x.size == 0:
        return {"n_calls": 0, "n_shrunk": 0}
    s = x[x < 1]
    q = np.quantile(s, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9]).tolist() if s.size else []
    hist, _ = np.histogram(x, bins=[0, 0.25, 0.5, 0.75, 1.0 - 1e-12, 1.0 + 1e-12])
    return {"n_calls": int(x.size), "n_shrunk": int(s.size), "shrunk_share": float(s.size / x.size),
            "x_frac_shrunk_quantiles_0_10_25_50_75_90": q, "x_frac_mean": float(x.mean()),
            "x_frac_hist_[0,.25,.5,.75,1),=1": hist.tolist()}  # fmt: skip


def _b2(run: rp.PathRunV2, ctx: dict) -> tuple[float, int]:
    """(b2) nợ treo vì đang chờ trễ k: HF < 1 cuối kịch bản, không thuộc b1 (từ chối vì lãi) hay dust."""
    p_end = ctx["price0"] * ctx["ratios"][-1]
    hf = fv.health_factor(run.final, p_end)
    wait = (hf < 1.0) & (run.hanging_debt_usd <= 0) & (run.dust_debt_usd <= 0)
    debt = fv.debt_usd(run.final, p_end).sum(axis=1)
    return float(debt[wait].sum()), int((wait & (debt > 0)).sum())


def run_combo(k: int, c: float, lam: float, no_route: tuple[str, ...] = NO_ROUTE_RESEARCH,
              ctx: dict | None = None) -> dict:  # fmt: skip
    """Một tổ hợp: ``run_path_v2`` (tự thu nhỏ, luật bụi BẬT, có đường tối thiểu), π = c, G = 0."""
    ctx = ctx or _CTX
    batch, users, tg = ctx["batch"], ctx["users"], ctx["tg"]
    t0 = time.time()
    imp = _model(ctx, tuple(no_route)).for_assets(batch.assets, lam)
    liq = Liquidator(g=1.0, delay=k, min_profit=c, gas=0.0, impact=imp)
    r = rp.run_path_v2(batch, ctx["price0"], ctx["E"], ctx["ratios"], liquidator=liq, with_minimum=True,
                       sizing=True, dust_shrink=True)  # fmt: skip
    e, xb_i = r.events, r.xb()
    hit = {users[i] for i in np.flatnonzero(r.n_liquidations() > 0)}
    ra = r.refused_by_asset
    by_asset = {batch.assets[j]: {kk: float(v[j]) for kk, v in ra.items()} for j in np.flatnonzero(ra["n"] > 0)}
    b2_usd, b2_n = _b2(r, ctx)
    row = {
        "k": k, "G": 0.0, "pi": c, "G_plus_pi": c, "lam": lam, "no_route": list(no_route),
        "n_sim": len(e["pos"]), "xb_sim": float(xb_i.sum()), "repaid_sim": float(e["debt_repaid_usd"].sum()),
        **_share(hit, ctx),
        "xb_neg_share": float((xb_i < 0).mean()), "xb_neg_usd": float(xb_i[xb_i < 0].sum()),
        "n_min": len(r.min_events["pos"]), "sizing": _xfrac(e["x_frac"]),
        **{k2: float(v) for k2, v in r.impact_totals().items()},
        "refused": int(r.refused.sum()), "refused_min": int(r.min_refused.sum()),
        "hanging_b1_usd": float(r.hanging_debt_usd.sum()), "hanging_b1_n": int((r.hanging_debt_usd > 0).sum()),
        "hanging_b2_usd": b2_usd, "hanging_b2_n": b2_n,
        "dust_usd": float(r.dust_debt_usd.sum()), "dust_n": int((r.dust_debt_usd > 0).sum()),
        "bad_debt_usd": float(r.bad_debt().sum()), "liq_profit_usd": float(r.liquidator_profit().sum()),
        "n_points": len(r.blocks), "refused_by_asset": by_asset, "seconds": round(time.time() - t0, 1),
    }  # fmt: skip
    row["L"] = loss(row["n_sim"], row["xb_sim"], tg)
    row["criteria"] = criteria(row, tg)
    return row


def _job(args: tuple) -> dict:
    return run_combo(*args)


# ---------------------------------------------------------------------------- baseline
def baseline_v2(ctx: dict) -> dict:
    """§8 v2: ``stress.run_v3`` (wei) trên dãy block E; XB = bonus wei − bonus làn tối thiểu (fast, k=0, không impact)."""
    t0 = time.time()
    wei, t_wei = g1.run_wei(ctx["positions"], ctx["path"], log_every=100)
    fast = rp.run_path_v2(ctx["batch"], ctx["price0"], ctx["E"], ctx["ratios"], with_minimum=True, dust_shrink=False)
    n_i = np.array([w.totals["n_liquidations"] for w in wei])
    bonus_i = np.array([w.totals["bonus_lost_usd"] for w in wei])
    xb_i = bonus_i - fast.min_per_position("bonus_usd")
    hit = {ctx["users"][i] for i in np.flatnonzero(n_i > 0)}
    row = {
        "engine": "stress.run_v3 (wei) trên E; đường tối thiểu: run_path_v2 làn tối thiểu (không impact, k=0)",
        "k": 0, "G_plus_pi": 0.0, "lam": None,
        "n_sim": int(n_i.sum()), "xb_sim": float(xb_i.sum()),
        "repaid_sim": float(sum(w.totals["debt_repaid_usd"] for w in wei)), **_share(hit, ctx),
        "xb_neg_share": float((xb_i < 0).mean()), "xb_neg_usd": float(xb_i[xb_i < 0].sum()),
        "n_min": len(fast.min_events["pos"]),
        "n_stop_reasons": sum(len(w.stop_reasons) for w in wei),
        "check_fast_same_path": {"n_sim": len(fast.events["pos"]), "xb_sim": float(fast.xb().sum()),
                                 "repaid_sim": float(fast.events["debt_repaid_usd"].sum())},
        "seconds_wei": round(t_wei, 1), "seconds": round(time.time() - t0, 1),
    }  # fmt: skip
    row["L"] = loss(row["n_sim"], row["xb_sim"], ctx["tg"])
    row["criteria"] = criteria(row, ctx["tg"])
    return row


def baseline_v1(ctx: dict, smoke: bool) -> dict:
    """Baseline v1 lưới 25 block (tham khảo): đọc ``data/sim_calib_oct2025.json``; smoke/thiếu file → chạy lại."""
    src = DATA / f"sim_calib_{ERA}.json"
    if not smoke and src.exists():
        row = json.loads(src.read_text())["baseline_s8"]
        return row | {"source": str(src.relative_to(ROOT))}
    from liqex.ingest import price_path as pp

    c1 = {"batch": ctx["batch"], "price0": ctx["price0"], "ratios": rp.path_ratios(pp.load(ERA), ctx["batch"].assets),
          "users": ctx["users"], "tg": ctx["tg"]}  # fmt: skip
    return v1.run_one(c1, 0, 0.0, None, None) | {"source": "chạy lại (v1.run_one, lưới 25 block)"}


# ---------------------------------------------------------------------------- lưu / tiếp tục
def out_path(smoke: bool) -> Path:
    return DATA / ("sim_calib_v2_smoke.json" if smoke else f"sim_calib_v2_{ERA}.json")


def load_state(dst: Path, header: dict) -> dict:
    """Trạng thái đã lưu (tiếp từ chỗ dừng) hoặc mới. Khác thiết lập (limit/smoke) → dừng, không trộn."""
    if not dst.exists():
        return header | {"grid": {}}
    st = json.loads(dst.read_text())
    for f in ("era", "smoke", "limit", "combos"):
        if st.get(f) != header[f]:
            raise SystemExit(f"{dst} có {f}={st.get(f)!r} ≠ {header[f]!r}; không trộn kết quả – kiểm tra file.")
    if st["git"]["commit"] != header["git"]["commit"]:
        print(f"CẢNH BÁO: file lưu từ commit {st['git']['commit'][:10]}, hiện {header['git']['commit'][:10]}",
              flush=True)  # fmt: skip
        st.setdefault("resumed_at_commits", []).append(header["git"])
    return st


def save(dst: Path, st: dict) -> None:
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False, default=float))
    tmp.replace(dst)


# ---------------------------------------------------------------------------- in, main
def fmt(r: dict) -> str:
    c = r["criteria"]
    ok = "".join("Y" if c[x] else "." for x in ("n", "xb", "repaid", "users"))
    lam = "-" if r["lam"] is None else r["lam"]
    s = r.get("sizing", {})
    return (f"k={r['k']:<2} c={r['G_plus_pi']:<4} λ={lam:<4}| N {r['n_sim']:>5} | XB {r['xb_sim'] / 1e6:7.3f}M | "
            f"trả {r['repaid_sim'] / 1e6:7.2f}M | user {r['user_share']:.3f}/{r['user_share_snapshot']:.3f} | "
            f"L {r['L']:.3f} | {ok} | thu nhỏ {s.get('n_shrunk', '-')}/{s.get('n_calls', '-')} "
            f"từ chối {r.get('refused', '-')} | {r['seconds']}s")  # fmt: skip


def finish(st: dict, ctx: dict) -> None:
    rows = list(st["grid"].values())
    best = choose(rows)
    st["chosen"] = {f: best[f] for f in ("k", "G", "pi", "G_plus_pi", "lam", "L")}
    st["calibration_pass"] = best["criteria"]["all"]
    st["added_value_vs_baseline_v2"] = best["L"] < st["baseline_v2"]["L"]
    if "chosen_with_cbbtc_s4_original" not in st:
        st["chosen_with_cbbtc_s4_original"] = run_combo(best["k"], best["pi"], best["lam"], NO_ROUTE_PREREG_S4, ctx)
    print(f"\n== Bảng {len(rows)} tổ hợp (user: /629 cohort / {len(ctx['users'])} snapshot; Y = đạt n/xb/trả/user) ==")
    for r in sorted(rows, key=lambda r: (r["k"], r["G_plus_pi"], r["lam"])):
        print(fmt(r))
    print(f"\nCHỌN: {fmt(best)}\n  -> hiệu chỉnh v2 {'ĐẠT' if st['calibration_pass'] else 'KHÔNG ĐẠT'} ({GATE_LABEL})")
    print(f"BASELINE §8 v2 (wei, E): {fmt(st['baseline_v2'])}")
    print(f"  -> có giá trị thêm (L chọn < L baseline v2): {st['added_value_vs_baseline_v2']}")
    print(f"BASELINE v1 lưới 25 block (tham khảo): {fmt(st['baseline_v1'])}")
    print(f"CHỌN + cbBTC §4 gốc: {fmt(st['chosen_with_cbbtc_s4_original'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--era", default=ERA)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--smoke", action="store_true", help=f"{len(SMOKE_COMBOS)} tổ hợp, {SMOKE_LIMIT} vị thế, file riêng")
    args = ap.parse_args(argv)
    require_era(args.era)
    sha = check_sha()
    if not sha["ok"]:
        for f, why in sha["mismatch"]:
            print(f"SHA LỆCH: {f}: {why}", file=sys.stderr)
        raise SystemExit("Dữ liệu đầu vào không khớp mục 'CHỐT v2' của prereg – dừng, không chạy.")
    print(f"sha256: {sha['n']}/{N_SHA} file khớp prereg", flush=True)
    limit = SMOKE_LIMIT if args.smoke else 0
    combos = list(SMOKE_COMBOS) if args.smoke else grid()
    ctx = load_ctx(limit)
    check_targets(ctx["tg"])
    dst = out_path(args.smoke)
    header = {
        "era": ERA, "smoke": args.smoke, "limit": limit, "combos": [list(c) for c in combos],
        "note": "SMOKE – thử script, KHÔNG phải kết quả" if args.smoke else "hiệu chỉnh v2 §5 (một lần, §7)",
        "git": v1._git(), "sha256_ok": True, "sha256_n": sha["n"], "gate_label": GATE_LABEL,
        "setup": {"rules": "V3", "g": 1.0, "p": 0.0, "alpha": 1.0, "price_path": "event (sim_event_path_oct2025.npz)",
                  "sizing": "tự thu nhỏ §2 (lưới 16 + chia đôi 24)", "dust_shrink": True, "window_blocks": 25,
                  "split_G_pi": "G = 0, π = G+π", "no_route": list(NO_ROUTE_RESEARCH),
                  "tie_break": "L, rồi k nhỏ, rồi G+π nhỏ, rồi |λ−1| nhỏ",
                  "n_positions": ctx["batch"].n, "n_event_blocks": len(ctx["E"])},
        "targets": {k: v for k, v in ctx["tg"].items() if k != "users_obs"} | {"n_users_obs": len(ctx["tg"]["users_obs"])},
        "tolerance": TOL | {"users_min": USER_MIN},
    }  # fmt: skip
    st = load_state(dst, header)
    print(f"[{ERA}] {ctx['batch'].n} vị thế, |E| = {len(ctx['E'])}; đã có {len(st['grid'])}/{len(combos)} tổ hợp "
          f"-> {dst.relative_to(ROOT)}", flush=True)  # fmt: skip
    if "baseline_v2" not in st:
        st["baseline_v2"] = baseline_v2(ctx)
        save(dst, st)
        print(f"baseline §8 v2: {fmt(st['baseline_v2'])}", flush=True)
    if "baseline_v1" not in st:
        st["baseline_v1"] = baseline_v1(ctx, args.smoke)
        save(dst, st)
    todo = [c for c in combos if key(*c) not in st["grid"]]
    t0 = time.time()
    with mp.get_context("spawn").Pool(max(1, args.workers), _init_worker, (limit,)) as pool:
        for i, row in enumerate(pool.imap_unordered(_job, todo), 1):
            st["grid"][key(row["k"], row["G_plus_pi"], row["lam"])] = row
            save(dst, st)
            el = time.time() - t0
            print(f"[{len(st['grid'])}/{len(combos)}] {fmt(row)} | {el:.0f}s, còn ~{el / i * (len(todo) - i):.0f}s",
                  flush=True)  # fmt: skip
    finish(st, ctx)
    st["seconds_last_session"] = round(time.time() - t0, 1)
    save(dst, st)
    print(f"Ghi {dst.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
