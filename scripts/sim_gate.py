"""Cổng §6b (prereg-montecarlo): engine nhanh (run_path) vs engine wei (stress.run_v3) trên snapshot thật.

Thiết lập §8: g=1, k=0, π=G=0, không impact, không tự cứu, đường giá thật ``data/price_paths/<era>.json``.
So từng vị thế: số vụ thanh lý, tổng nợ đã trả, tổng bonus (engine wei không có đường tối thiểu nên
"XB" ở đây là bonus tổng ``bonus_lost_usd``; đường tối thiểu được kiểm riêng ở tests/test_sim_minpath.py),
HF từng bước (tương đối). Tiêu chí: vụ lệch <= 1%, tổng nợ/bonus lệch <= 1%, HF lệch <= 1e-6.

    uv run python scripts/sim_gate.py --era oct2025 [--limit N]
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

from liqex.engine import v3_rules as v3
from liqex.engine.stress import run_v3
from liqex.engine.types import PositionState
from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim.agents import Liquidator
from liqex.sim.run_path import (
    EVENT_KEYS,
    MAX_LIQ_PER_POINT,
    _due_now,
    _liquidate_point,
    greedy_step,
    path_ratios,
    run_path,
)
from liqex.sim.snapshot import load_snapshot

ERAS = ("oct2025", "jan2026")
TOL_COUNT = 0.01  # tỷ lệ vị thế lệch số vụ, tỷ lệ lệch tổng
TOL_TOTAL = 0.01
TOL_HF = 1e-6
SCOPE_DEBT_USD = 1.0  # "Lệch prereg" 2026-11-17: HF chỉ xét bước có nợ >= $1 VÀ thế chấp >= $100
SCOPE_COLL_USD = 100.0
DUST_USD = 0.05 # số dư khác 0 nhỏ hơn ngưỡng này coi là "bụi" nghi ngờ


def wei_hf_matrix(wei: list) -> np.ndarray:
    """(T, N) HF của engine wei; inf khi không có nợ."""
    return np.array([[np.inf if h is None else h for _, h in w.hf_series] for w in wei]).T


def hf_rel_error(fast_hf: np.ndarray, wei_hf: np.ndarray) -> np.ndarray:
    """(T, N) sai số tương đối |f - w| / w; hai bên cùng inf tính là 0."""
    both_inf = np.isinf(fast_hf) & np.isinf(wei_hf)
    f, w = np.where(both_inf, 1.0, fast_hf), np.where(both_inf, 1.0, wei_hf)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.abs(f - w) / w


def dust_assets(pos: PositionState) -> list[str]:
    """Tài sản có số dư (aToken hoặc nợ) khác 0 nhưng dưới DUST_USD."""
    out = []
    for r in pos.reserves:
        for bal in (v3.a_token_balance(r), v3.variable_debt_balance(r)):
            usd = bal / r.asset_unit * r.price / 1e8
            if 0 < bal and usd < DUST_USD:
                out.append(r.symbol)
    return sorted(set(out))


def run_wei(positions: list[PositionState], path: pp.PricePath, log_every: int = 25) -> tuple[list, float]:
    t0, out = time.time(), []
    for i, p in enumerate(positions):
        out.append(run_v3(p, path))
        if log_every and (i + 1) % log_every == 0:
            el = time.time() - t0
            print(f"  wei {i + 1}/{len(positions)}  {el:.0f}s  (~{el / (i + 1) * len(positions):.0f}s tổng)",
                  flush=True)  # fmt: skip
    return out, time.time() - t0


def short(addr: str) -> str:
    return f"{addr[:6]}…{addr[-4:]}"


def quant_bound(pos: PositionState, fast, price0: np.ndarray, ratios: np.ndarray, i: int, t: int,
                n_events: int) -> float:  # fmt: skip
    """Cận sai số tương đối của HF do wei làm tròn (số liệu phụ, KHÔNG thay tiêu chí 1e-6).

    Wei làm tròn số thế chấp thu về / nợ trả tới 1 đơn vị nhỏ nhất của token (mỗi vụ), và USD từng
    tài sản về 1e-8 (base). Cận = n_vụ × (đơn vị nhỏ nhất × giá × lt) / tổng thế chấp có trọng số
    + n_vụ × (đơn vị nợ × giá) / nợ + (số tài sản × 1e-8) / nợ, tại giá bước ``t``, số dư cuối của fast.
    """
    b, price = fast.final, price0[i] * ratios[t]
    col = {a: j for j, a in enumerate(b.assets)}
    w_sum = float((np.where(b.coll_on[i], b.coll[i] * price, 0.0) * b.lt[i]).sum())
    d_sum = float((b.debt[i] * price).sum())
    if w_sum <= 0 or d_sum <= 0:
        return float("inf")
    n_ev = max(n_events, 1)
    c_q = max((b.lt[i, col[r.asset.lower()]] * price[col[r.asset.lower()]] / r.asset_unit
               for r in pos.reserves if b.coll_on[i, col[r.asset.lower()]]), default=0.0)  # fmt: skip
    d_q = max((price[col[r.asset.lower()]] / r.asset_unit for r in pos.reserves), default=0.0)
    return n_ev * c_q / w_sum + n_ev * d_q / d_sum + len(pos.reserves) * 1e-8 / d_sum


def replay_sizes(batch: fv.Batch, price0: np.ndarray, ratios: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(T, N)`` nợ USD và thế chấp USD (cờ bật) ở từng bước, TRƯỚC thanh lý của bước đó.

    Chạy lại đúng vòng của ``run_path`` ở thiết lập cổng (g=1, không trễ, không mask/tự cứu) để lấy
    số dư từng bước; ``run_path`` không lưu chúng. Test kiểm HF của bản chạy lại == ``PathRun.hf``."""
    liq, b = Liquidator(g=1.0), batch.copy()
    n_t = ratios.shape[0]
    debt, coll = np.empty((n_t, b.n)), np.empty((n_t, b.n))
    ev = {k: [] for k in EVENT_KEYS}
    due, blocked, step = np.full(b.n, -1), np.zeros(b.n, dtype=bool), greedy_step(liq.g)
    for t in range(n_t):
        price = price0 * ratios[t]
        debt[t] = fv.debt_usd(b, price).sum(axis=1)
        coll[t] = fv.collateral_usd(b, price).sum(axis=1)
        rows = _due_now(fv.health_factor(b, price), due, t, liq.delay, 1.0)
        _liquidate_point(b, price, t, rows, step, 1.0, MAX_LIQ_PER_POINT, ev, liq, blocked)
    return debt, coll


def hf_scope_mask(debt: np.ndarray, coll: np.ndarray) -> np.ndarray:
    """``(T, N)`` bước được xét theo "Lệch prereg" 2026-11-17: nợ >= $1 VÀ thế chấp >= $100."""
    return (debt >= SCOPE_DEBT_USD) & (coll >= SCOPE_COLL_USD)


def compare(positions: list[PositionState], wei: list, fast, *, price0=None, ratios=None,
            sizes: tuple[np.ndarray, np.ndarray] | None = None) -> dict:  # fmt: skip
    """Số đo cổng §6b + danh sách vị thế vi phạm. Hàm thuần: test được với fixture nhỏ.

    Nếu có ``price0`` ``(N, A)`` và ``ratios`` ``(T, A)``, mỗi vi phạm HF kèm ``quant_bound`` và cờ
    ``explained`` (sai số HF <= 2 × cận lượng tử hoá của wei).

    ``sizes = (debt_usd, coll_usd)`` cùng dạng ``(T, N)`` (từ :func:`replay_sizes`) bật tiêu chí HF theo
    "Lệch prereg": ``max_hf_rel_dev`` / ``n_hf_bad_dev`` / ``pass_dev``. Không có ``sizes`` thì tiêu chí
    lệch = tiêu chí gốc (không loại bước nào). ``pass`` luôn là theo chữ gốc."""
    n = len(positions)
    n_w = np.array([w.totals["n_liquidations"] for w in wei])
    n_f = fast.n_liquidations()
    rep_w = np.array([w.totals["debt_repaid_usd"] for w in wei])
    bon_w = np.array([w.totals["bonus_lost_usd"] for w in wei])
    rep_f, bon_f = fast.per_position("debt_repaid_usd"), fast.per_position("bonus_usd")
    rel = hf_rel_error(fast.hf, wei_hf_matrix(wei))
    rel_pos = np.nanmax(np.where(np.isfinite(rel), rel, np.inf), axis=0)
    t_worst = np.argmax(np.where(np.isfinite(rel), rel, np.inf), axis=0)
    rel_inf = np.where(np.isfinite(rel), rel, np.inf)
    scope = np.ones_like(rel, dtype=bool) if sizes is None else hf_scope_mask(*sizes)
    rel_dev_pos = np.where(scope, rel_inf, 0.0).max(axis=0)
    bad_hf_dev = np.flatnonzero(rel_dev_pos > TOL_HF)

    def tot(f: float, w: float) -> float:
        return abs(f - w) / w if w else (0.0 if f == 0 else float("inf"))

    mism = np.flatnonzero(n_f != n_w)
    bad_hf = np.flatnonzero(rel_pos > TOL_HF)
    viol = []
    for i in sorted(set(mism.tolist()) | set(bad_hf.tolist())):
        p, w = positions[i], wei[i]
        why = []
        if n_f[i] != n_w[i]:
            why.append(f"số vụ fast={n_f[i]} wei={n_w[i]}")
        if rel_pos[i] > TOL_HF:
            why.append(f"HF lệch {rel_pos[i]:.2e} tại bước {int(t_worst[i])}")
        why += [f"wei dừng: {s['reason']}" for s in w.stop_reasons[:2]]
        if "bad_debt" in w.flags:
            why.append("có bad debt (burn nợ)")
        if dust_assets(p):
            why.append("nghi bụi wei: " + ",".join(dust_assets(p)))
        rec = {
            "user": short(p.user), "assets": sorted({r.symbol for r in p.reserves}),
            "n_wei": int(n_w[i]), "n_fast": int(n_f[i]), "max_hf_rel": float(rel_pos[i]),
            "max_hf_rel_dev": float(rel_dev_pos[i]), "reasons": why,
        }  # fmt: skip
        if price0 is not None and rel_pos[i] > TOL_HF and n_f[i] == n_w[i]:
            qb = quant_bound(p, fast, price0, ratios, i, int(t_worst[i]), int(n_w[i]))
            rec["quant_bound"], rec["explained"] = float(qb), bool(rel_pos[i] <= 2 * qb)
            if rec["explained"]:
                rec["reasons"].append(f"lượng tử hoá wei: cận {qb:.2e} >= HF lệch/2")
        viol.append(rec)
    m = {
        "n_positions": n,
        "n_liq_wei": int(n_w.sum()), "n_liq_fast": int(n_f.sum()),
        "n_mismatch": int(mism.size), "mismatch_frac": mism.size / n if n else 0.0,
        "debt_repaid_wei": float(rep_w.sum()), "debt_repaid_fast": float(rep_f.sum()),
        "debt_repaid_rel": tot(rep_f.sum(), rep_w.sum()),
        "bonus_wei": float(bon_w.sum()), "bonus_fast": float(bon_f.sum()),
        "bonus_rel": tot(bon_f.sum(), bon_w.sum()),
        "max_hf_rel": float(rel_pos.max()) if n else 0.0, "n_hf_bad": int(bad_hf.size),
        "max_hf_rel_dev": float(rel_dev_pos.max()) if n else 0.0, "n_hf_bad_dev": int(bad_hf_dev.size),
        "hf_scope_frac": float(scope.mean()) if n else 1.0,
    }  # fmt: skip
    m["pass"] = {  # theo chữ gốc §6b
        "count": bool(m["mismatch_frac"] <= TOL_COUNT),
        "debt_repaid": bool(m["debt_repaid_rel"] <= TOL_TOTAL),
        "bonus": bool(m["bonus_rel"] <= TOL_TOTAL),
        "hf": bool(m["max_hf_rel"] <= TOL_HF),
    }
    # theo "Lệch prereg" 2026-11-17: chỉ khác ở HF (bước nợ >= $1 và thế chấp >= $100)
    m["pass_dev"] = {**m["pass"], "hf": bool(m["max_hf_rel_dev"] <= TOL_HF)}
    return {"metrics": m, "violations": viol}


def run_fast(positions: list[PositionState], path: pp.PricePath, with_inputs: bool = False):
    batch, price0 = fv.from_positions(positions)
    ratios = path_ratios(path, batch.assets)
    t0 = time.time()
    res = run_path(batch, price0, ratios, with_minimum=False)
    dt = time.time() - t0
    return (res, dt, price0, ratios) if with_inputs else (res, dt)


def snapshot_path(era: str) -> Path:
    return ROOT / "data" / f"sim_snapshots_{era}.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--era", choices=ERAS, required=True)
    ap.add_argument("--limit", type=int, default=0, help="chỉ lấy N vị thế đầu (thử nhanh)")
    args = ap.parse_args(argv)

    path = pp.load(args.era)
    positions = load_snapshot(snapshot_path(args.era))
    if args.limit:
        positions = positions[: args.limit]
    print(f"{args.era}: {len(positions)} vị thế, đường giá {path.n_points} điểm", flush=True)
    fast, t_fast, price0, ratios = run_fast(positions, path, with_inputs=True)
    print(f"fast: {t_fast:.2f}s", flush=True)
    wei, t_wei = run_wei(positions, path)
    print(f"wei: {t_wei:.0f}s", flush=True)
    batch, _ = fv.from_positions(positions)
    sizes = replay_sizes(batch, price0, ratios)
    rep = compare(positions, wei, fast, price0=price0, ratios=ratios, sizes=sizes)
    rep["era"], rep["limit"] = args.era, args.limit
    rep["seconds"] = {"fast": t_fast, "wei": t_wei}
    suffix = f"_limit{args.limit}" if args.limit else ""
    out = ROOT / "data" / f"sim_gate_{args.era}{suffix}.json"
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    print_summary(rep, out)
    return 0 if all(rep["metrics"]["pass_dev"].values()) else 1


def print_summary(rep: dict, out: Path) -> None:
    m = rep["metrics"]
    ok = lambda b: "ĐẠT" if b else "KHÔNG ĐẠT"
    pas = m["pass"]
    print("== Tiêu chí GỐC (chữ prereg §6b) ==")
    print(f"Số vụ: wei {m['n_liq_wei']} fast {m['n_liq_fast']}; vị thế lệch {m['n_mismatch']}/"
          f"{m['n_positions']} = {m['mismatch_frac']:.2%} (<=1%): {ok(pas['count'])}")  # fmt: skip
    print(f"Nợ đã trả: wei {m['debt_repaid_wei']:.2f} fast {m['debt_repaid_fast']:.2f} "
          f"lệch {m['debt_repaid_rel']:.2e} (<=1%): {ok(pas['debt_repaid'])}")  # fmt: skip
    print(f"Bonus: wei {m['bonus_wei']:.2f} fast {m['bonus_fast']:.2f} "
          f"lệch {m['bonus_rel']:.2e} (<=1%): {ok(pas['bonus'])}")  # fmt: skip
    print(f"HF lệch tối đa {m['max_hf_rel']:.2e} (<=1e-6), {m['n_hf_bad']} vị thế vượt: {ok(pas['hf'])}")
    print(f"== Tiêu chí LỆCH (Lệch prereg 2026-11-17: HF chỉ khi nợ>=$1 & thế chấp>=$100; "
          f"{m['hf_scope_frac']:.1%} số ô (bước×vị thế) được xét) ==")  # fmt: skip
    print(f"HF lệch tối đa {m['max_hf_rel_dev']:.2e} (<=1e-6), {m['n_hf_bad_dev']} vị thế vượt: "
          f"{ok(m['pass_dev']['hf'])}")  # fmt: skip
    print(f"TỔNG KẾT (theo tiêu chí lệch): {ok(all(m['pass_dev'].values()))}; "
          f"theo chữ gốc: {ok(all(pas.values()))}")  # fmt: skip
    hf_v = [v for v in rep["violations"] if "explained" in v]
    if hf_v:
        print(f"  (phụ) vi phạm HF giải thích được bằng lượng tử hoá wei: "
              f"{sum(v['explained'] for v in hf_v)}/{len(hf_v)}")  # fmt: skip
    for v in rep["violations"][:15]:
        print(f"  - {v['user']} {','.join(v['assets'])}: {'; '.join(v['reasons'])}")
    if len(rep["violations"]) > 15:
        print(f"  … và {len(rep['violations']) - 15} vị thế khác (xem {out.name})")
    print(f"Ghi {out}")


if __name__ == "__main__":
    raise SystemExit(main())
