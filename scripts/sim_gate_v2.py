"""Cổng v2 §6 (prereg-montecarlo-v2): ``run_path_v2`` vs engine wei (``stress.run_v3``) trên CÙNG dãy block sự kiện E.

Thiết lập: g=1, k=0, không impact, G+π=0, không tự cứu, đường giá sự kiện ``data/sim_event_path_<era>.npz``.
Engine wei không sửa: nhận một ``PricePath`` có ``blocks`` = E và giá mỗi tài sản tại mỗi e (``EventPricePath``).
Tiêu chí như cổng v1 (``scripts/sim_gate.py``: số vụ lệch <= 1%, tổng nợ trả / bonus lệch <= 1%, HF lệch <= 1e-6;
báo cả theo chữ §6b gốc và theo "Lệch prereg" nợ >= $1 & thế chấp >= $100). Chạy chính: luật v2 đầy đủ (tự thu
nhỏ + quy tắc bụi §2); phụ: ``dust_shrink=False`` (lệnh để lại bụi bị từ chối như wei). Đo thêm thời gian 1 lần
chạy v2 có impact λ=1 (``BlockUniImpact``, có đường tối thiểu).

    uv run python scripts/sim_gate_v2.py --era oct2025 [--limit N] [--skip-impact]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import sim_gate as g1

from liqex.ingest import price_path as pp
from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim.agents import Borrower, Liquidator
from liqex.sim.snapshot import load_snapshot

DATA = ROOT / "data"


@dataclass
class EventPricePath(pp.PricePath):
    """``PricePath`` mà ``blocks`` = dãy block sự kiện E (thay lưới đều); ``prices[i]`` = giá cuối block E[i]."""

    event_blocks: list[int] = field(default_factory=list)

    @property
    def blocks(self) -> list[int]:
        return self.event_blocks[: self.n_points]


def event_path(era: str) -> tuple[EventPricePath, np.ndarray]:
    z = np.load(DATA / f"sim_event_path_{era}.npz", allow_pickle=False)
    v1 = pp.load(era)
    E = z["blocks"].astype(np.int64)
    assets = {}
    for j, (addr, sym) in enumerate(zip(z["assets"], z["symbols"], strict=True)):
        a1 = v1.asset(str(addr))
        assets[str(addr)] = pp.AssetPath(str(sym), a1.decimals if a1 else 18, [str(int(x)) for x in z["prices"][:, j]])
    path = EventPricePath(era, int(E[0]), int(E[-1]), 1, v1.oracle, assets, v1.source_block_registry, E.tolist())
    assert int(E[0]) == v1.start and (np.diff(E) > 0).all(), "E[0] phải = block snapshot, E tăng ngặt"
    return path, E


def replay_sizes_v2(batch, price0, E, ratios, dust_shrink: bool):
    """(T, N) nợ / thế chấp USD trước thanh lý ở từng e (đúng vòng ``run_path_v2`` thiết lập cổng, k=0)."""
    lane = rp._Lane(batch.copy(), False, np.zeros(batch.n, dtype=bool), 25)
    debt, coll, hf = (np.empty((len(E), batch.n)) for _ in range(3))
    liq, bor = Liquidator(), Borrower()
    for ti, blk in enumerate(E):
        price = price0 * ratios[ti]
        debt[ti] = fv.debt_usd(lane.b, price).sum(axis=1)
        coll[ti] = fv.collateral_usd(lane.b, price).sum(axis=1)
        hf[ti] = lane.step(price, ti, int(blk), True, liq, bor, rp.MAX_LIQ_PER_POINT, True, dust_shrink, lambda x: None)
    return debt, coll, hf


def run_fast(batch, price0, E, ratios, dust_shrink: bool):
    t0 = time.time()
    res = rp.run_path_v2(batch, price0, E, ratios, with_minimum=False, dust_shrink=dust_shrink)
    return res, time.time() - t0


def gate(positions, wei, batch, price0, E, ratios, dust_shrink: bool) -> dict:
    fast, dt = run_fast(batch, price0, E, ratios, dust_shrink)
    assert (fast.blocks == E).all(), "k=0: thời điểm đánh giá phải đúng = E"
    debt, coll, hf = replay_sizes_v2(batch, price0, E, ratios, dust_shrink)
    np.testing.assert_array_equal(hf, fast.hf)
    rep = g1.compare(positions, wei, fast, price0=price0, ratios=ratios, sizes=(debt, coll))
    x = fast.events["x_frac"]
    rep["sizing"] = {"n_calls": int(x.size), "n_shrunk": int((x < 1).sum()),
                     "x_frac_min": float(x.min()) if x.size else 1.0}  # fmt: skip
    rep["seconds_fast"] = dt
    return rep


def time_impact(batch, price0, E, ratios, era: str) -> dict:
    from liqex.sim import impact_model as im

    t0 = time.time()
    model = im.BlockUniImpact(era, int(E[0]), int(E[-1]))
    t_load = time.time() - t0
    liq = Liquidator(impact=model.for_assets(batch.assets, 1.0))
    t0 = time.time()
    run = rp.run_path_v2(batch, price0, E, ratios, liquidator=liq, with_minimum=True)
    t_run = time.time() - t0
    x = run.events["x_frac"]
    return {"seconds_load_model": t_load, "seconds_run": t_run, "n_points": len(run.blocks),
            "n_calls": int(x.size), "n_shrunk": int((x < 1).sum()), "n_min_calls": len(run.min_events["pos"]),
            "impact_usd": float(run.events["impact_usd"].sum()),
            "refused": int(run.refused.sum()), "hanging_debt_usd": float(run.hanging_debt_usd.sum())}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--era", choices=("oct2025",), required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-impact", action="store_true")
    args = ap.parse_args(argv)

    path, E = event_path(args.era)
    positions = load_snapshot(g1.snapshot_path(args.era))
    if args.limit:
        positions = positions[: args.limit]
    batch, price0 = fv.from_positions(positions)
    ratios = rp.path_ratios(path, batch.assets)
    print(f"{args.era}: {len(positions)} vị thế, {len(E)} block sự kiện E", flush=True)
    wei, t_wei = g1.run_wei(positions, path)
    print(f"wei: {t_wei:.0f}s", flush=True)
    rep = gate(positions, wei, batch, price0, E, ratios, dust_shrink=True)
    rep_nd = gate(positions, wei, batch, price0, E, ratios, dust_shrink=False)
    rep.update(era=args.era, limit=args.limit, n_event_blocks=len(E), seconds={"wei": t_wei, "fast": rep.pop("seconds_fast")})
    rep["no_dust_shrink"] = {"metrics": rep_nd["metrics"], "sizing": rep_nd["sizing"],
                             "violations": rep_nd["violations"], "seconds_fast": rep_nd["seconds_fast"]}  # fmt: skip
    if not args.skip_impact:
        rep["impact_lambda1"] = time_impact(batch, price0, E, ratios, args.era)
        print(f"impact λ=1: {json.dumps(rep['impact_lambda1'])}", flush=True)
    out = DATA / f"sim_gate_v2_{args.era}{f'_limit{args.limit}' if args.limit else ''}.json"
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    print(f"== Chạy chính (tự thu nhỏ + quy tắc bụi §2); lệnh tự thu nhỏ: {rep['sizing']} ==")
    g1.print_summary(rep, out)
    print(f"== Phụ: dust_shrink=False; lệnh tự thu nhỏ: {rep_nd['sizing']} ==")
    g1.print_summary(rep_nd, out)
    return 0 if all(rep["metrics"]["pass_dev"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
