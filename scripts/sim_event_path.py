"""Prereg v2 §3: đường giá theo sự kiện oracle + kiểm chứng §3c với đường v1 (offline, không RPC).

    uv run python scripts/sim_event_path.py [--scenario oct2025] [--cutoff 60] [--save]

In bảng kiểm chứng theo tài sản (số cặp, số lệch > 1e-8, lệch max, điểm lưới v1 đổi mà thiếu sự kiện),
so quy tắc SVR (cutoff) với bỏ quy tắc, thống kê |E|. ``--save`` ghi ``data/sim_event_path_{đợt}.npz``.
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from liqex.engine import v3_rules as v3
from liqex.ingest import price_path
from liqex.sim import event_path as ep
from liqex.sim import oracle_sources as osrc
from liqex.sim import snapshot

SCENARIOS = ("oct2025", "jan2026")


def relevant_assets(scenario: str) -> tuple[set[str], dict[str, float]]:
    """Tài sản có trong ≥ 1 vị thế snapshot (thế chấp hoặc nợ) và nợ D0 (USD) theo tài sản."""
    rel: set[str] = set()
    debt: dict[str, float] = {}
    for pos in snapshot.load_snapshot(ROOT / "data" / f"sim_snapshots_{scenario}.json"):
        for r in pos.reserves:
            a = r.asset.lower()
            if r.is_borrowed:
                rel.add(a)
                debt[a] = debt.get(a, 0.0) + v3.variable_debt_balance(r) / r.asset_unit * r.price / 1e8
            if r.used_as_collateral and v3.a_token_balance(r) > 0:
                rel.add(a)
    return rel, debt


def run(scenario: str, cutoff: int | None, save: bool, show_assets: bool = False) -> None:
    src = osrc.load()["scenarios"][scenario]
    pp = price_path.load(scenario)
    grid = pp.blocks
    v1 = {a: [int(x) for x in pp.asset(a).prices] for a in src["assets"] if pp.asset(a)}
    logs = ep.read_logs(scenario)
    rel, debt = relevant_assets(scenario)
    ctx, series = ep.build_series(src, src["start"], grid, v1, logs, ep.SvrRule(cutoff))
    _, series0 = ep.build_series(src, src["start"], grid, v1, logs, ep.SvrRule(None))
    print(f"== {scenario} [{src['start']}, {src['end']}] lưới {len(grid)} điểm, cutoff SVR = {cutoff}")
    if show_assets:
        print(f"{'tài sản':20s} nhóm  lq  cặp  lệch  max  đổi  thiếu  R mọi/lớn maxΔ   | bỏ-SVR: lệch  khớp%")
    total_debt = sum(debt.values())
    fails = []
    summary: dict[str, list[int]] = {}  # nhóm -> [tài sản, cặp, lệch, max, thiếu, cặp SVR, lệch bỏ-SVR]
    for a, s in series.items():
        if a not in v1:
            continue
        c = ep.check(s, grid, v1[a])
        c0 = ep.check(series0[a], grid, v1[a])
        svr = any(x in logs.dual for x in osrc.aggregators(info_tree(src, a)))
        row = summary.setdefault(c.group, [0] * 7)
        row[0] += 1
        row[1] += c.pairs
        row[2] += c.mismatched
        row[3] = max(row[3], c.max_diff)
        row[4] += c.uncovered
        if svr and "C" not in c.group and "D" not in c.group:
            row[5] += c0.pairs
            row[6] += c0.mismatched
        if not show_assets:
            continue
        extra = f"| {c0.mismatched:4d}  {100 * (1 - c0.mismatched / c0.pairs):6.2f}" if svr else "|"
        if "C" in c.group:
            r = f"{c.ratio_jumps:3d}/{c.ratio_jumps_big:3d} {c.ratio_jump_max:.1e}"
            extra += f"  R lớn bỏ-SVR: {c0.ratio_jumps_big}" if svr else ""
        else:
            r = ""
        lq = "x" if a.lower() in rel else "."
        print(f"{c.symbol:20s} {c.group:5s} {lq:2s} {c.pairs:4d} {c.mismatched:5d} {c.max_diff:4d} "
              f"{c.changed_points:4d} {c.uncovered:5d} {r:15s} {extra}")
        for n in s.notes:
            print("    note:", n)
    for a, s in series.items():
        c = ep.check(s, grid, v1[a])
        if (c.mismatched or c.uncovered) and "D" not in c.group and a.lower() in rel:
            fails.append((c.symbol, debt.get(a.lower(), 0.0) / total_debt if total_debt else 0.0))
    print("nhóm   tài sản    cặp  lệch>1e-8  max  thiếu sự kiện | SVR bỏ quy tắc: lệch/cặp (khớp%)")
    for g, (n, pairs, bad, mx, unc, p0, b0) in sorted(summary.items()):
        tail = f"| {b0}/{p0} ({100 * (1 - b0 / p0):.2f}%)" if p0 else "|"
        print(f"{g:5s} {n:7d} {pairs:7d} {bad:9d} {mx:4d} {unc:8d}       {tail}")
    changed = sum(any(v1[a][i] != v1[a][i - 1] for a in series
                      if a.lower() in rel and series[a].interp is None) for i in range(1, len(grid)))
    print(f"bước lưới v1 có ≥ 1 tài sản liên quan không-liên-tục đổi giá: {changed}/{len(grid) - 1}")
    print("không đạt (liên quan):", [(f, f"{w:.2%} nợ D0") for f, w in fails] or "không")
    print("round SVR mơ hồ do slot trống:", {k[:10]: v for k, v in ctx.ambiguous.items() if v})
    path = ep.event_path(scenario, src["start"], src["end"], series, rel)
    gaps = [b - a for a, b in zip(path.blocks, path.blocks[1:])]
    print(f"|E| = {len(path.blocks) - 1} block sự kiện ({len(path.assets)} tài sản liên quan); "
          f"khoảng cách trung vị {statistics.median(gaps)} block, max {max(gaps)}; lưới v1 {len(grid) - 1} bước")
    if save:
        out = ROOT / "data" / f"sim_event_path_{scenario}.npz"
        ep.save_npz(path, out, svr_cutoff=-1 if cutoff is None else cutoff)
        print("ghi", out)


def info_tree(src: dict, a: str) -> dict:
    info = src["assets"][a]
    return info.get("tree_end") or info["tree_start"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=SCENARIOS, action="append")
    ap.add_argument("--cutoff", type=int, default=60)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--assets", action="store_true", help="in bảng từng tài sản")
    args = ap.parse_args()
    for sc in args.scenario or SCENARIOS:
        run(sc, args.cutoff, args.save, args.assets)


if __name__ == "__main__":
    main()
