"""Nhiều loại liquidator cạnh tranh dị biệt (prereg-montecarlo-v3 §2).

Mỗi loại j có (d_j trễ block, route DEX/KHO, I_j USD nợ trả mỗi block, θ_j tỷ lệ phí ưu tiên, c lệnh/vị thế/block).
Cỡ lệnh: ``x*_j = max{x <= X_j : (1 − θ_j)·π(x) >= π}`` bằng thuật toán sizing v2 (lưới 16 + chia đôi 24 + luật
bụi), ``X_j = min(X, I_j còn lại)`` (KHO) hoặc ``X`` (DEX). DEX tính impact trên cửa sổ V dùng chung; KHO impact 0,
không cộng V. Phí ưu tiên ``θ_j·π(x*)`` chỉ trừ vào lãi liquidator. Loại θ_j >= 1 không bao giờ hành động (Làm rõ v3 (1)).
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from liqex.sim import fast_v3 as fv
from liqex.sim import run_path as rp
from liqex.sim import sizing as sz
from liqex.sim.agents import Liquidator
from liqex.sim.run_path import PROFIT_TOL, _WindowAccept

DEX, KHO = "DEX", "KHO"


@dataclass(frozen=True)
class LiqType:
    name: str
    d: int  # trễ, block (đã làm tròn LÊN – Làm rõ v3 (2))
    route: str = DEX  # DEX | KHO
    cap_usd: float = math.inf  # I_j: USD nợ trả tối đa mỗi block (KHO); DEX = ∞
    theta: float = 0.0
    c: int = 1  # lệnh tối đa / vị thế / block

    @property
    def kho(self) -> bool:
        return self.route == KHO

    @property
    def acts(self) -> bool:
        """θ >= 1: (1 − θ)·π(x) >= π không có nghĩa kinh tế → loại không bao giờ ra lệnh."""
        return self.theta < 1.0


def load_types(path: Path) -> list[LiqType]:
    """Đọc ``data/sim_liquidators_<era>.json``: d làm tròn LÊN số nguyên, I null → ∞, c chung."""
    js = json.loads(Path(path).read_text())
    c = int(js["c"])
    out = []
    for t in js["types"]:
        cap = math.inf if t["I_usd"] is None else float(t["I_usd"])
        out.append(LiqType(t["type"], math.ceil(float(t["d"])), t["R"], cap, float(t["theta"]), c))
    return out


def size_one(pr: sz.Prepared, i: int, liq: Liquidator, acc: _WindowAccept | None, t: LiqType, i_left: float,
             dust_shrink: bool = True):  # fmt: skip
    """Cỡ lệnh của loại ``t`` cho dòng ``i`` (không ghi gì vào ``acc``).

    Trả ``(x, e, dust, x_cap)``: ``x`` None = không lệnh; ``e`` = số đo của lệnh cỡ ``x`` (hoặc ``x_cap`` nếu None):
    (seized, repaid, fee, capped, bonus_usd, (marg[3], tổng mới, tok, usd)); ``x_cap = X_j``."""
    pc, pd, c = pr.pc[i], pr.pd[i], int(pr.col[i])
    x_max = float(pr.x_max[i])
    x_cap = min(x_max, i_left / pd) if t.kho and math.isfinite(i_left) else x_max
    use_acc = acc is not None and not t.kho
    memo: dict[float, tuple] = {}

    def evaluate(x: float):
        if x not in memo:
            s, r, f, cap = sz.amounts(pr, i, x)
            tr = acc.trial(c, s, s * pc) if use_acc else (np.zeros(3), None, None, None)
            memo[x] = (s, r, f, cap, s * pc - r * pd, tr)
        return memo[x]

    def ok(x: float) -> bool:
        e = evaluate(x)
        return (1.0 - t.theta) * (e[4] - e[5][0][0] - liq.gas) >= liq.min_profit - PROFIT_TOL

    if not t.acts or x_cap <= 0:
        return None, evaluate(x_max), False, x_cap
    x = sz.find_size(ok, x_cap)
    dust = False
    if x is not None and sz.leaves_dust(pr, i, x):
        x2 = sz.dust_cap(pr, i, x) if dust_shrink else 0.0
        x = x2 if x2 > 0 and ok(x2) else None
        dust = x is None
    return x, evaluate(x_cap if x is None else x), dust, x_cap


def sized_round_v3(sub: fv.Batch, p: np.ndarray, liq: Liquidator, acc: _WindowAccept | None,
                   types: Sequence[LiqType], tidx: np.ndarray, i_left: np.ndarray, dust_shrink: bool = True):  # fmt: skip
    """Một vòng: dòng ``r`` do loại ``types[tidx[r]]`` ra ≤ 1 lệnh; thứ tự dòng như v2 (bonus/seized giảm dần).

    ``i_left`` (M,) = I_j còn lại trong block, trừ dần tại chỗ (KHO). Với θ = 0, DEX, I = ∞ trùng
    ``run_path._sized_round``. Trả ``(after, ran, rec, dust, bad, capx)``; ``capx`` = KHO hết vốn (X_j = 0)."""
    pr = sz.prepare(sub, p, liq.g)
    n = sub.n
    seized, repaid, fee, xs = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    capped = np.zeros(n, dtype=bool)
    marg, ran, dust, bad = np.zeros((3, n)), np.zeros(n, dtype=bool), np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    capx = np.zeros(n, dtype=bool)
    s_usd, b_usd, prio = np.zeros(n), np.zeros(n), np.zeros(n)
    cand = [i for i in np.flatnonzero(pr.x_max > 0) if sz.amounts(pr, i, pr.x_max[i])[1] > 0]
    ratio = {i: 1.0 - 1.0 / pr.bonus[i] for i in cand}
    for i in sorted(cand, key=lambda i: -ratio[i]):
        j = int(tidx[i])
        t = types[j]
        x, e, dust[i], x_cap = size_one(pr, i, liq, acc, t, float(i_left[j]), dust_shrink)
        s_usd[i], b_usd[i], marg[:, i] = e[0] * pr.pc[i], e[4], e[5][0]
        if x is None:
            capx[i] = t.acts and x_cap <= 0
            bad[i] = t.acts and not dust[i] and not capx[i]
            continue
        ran[i], xs[i] = True, x / float(pr.x_max[i])
        seized[i], repaid[i], fee[i], capped[i] = e[0], e[1], e[2], e[3]
        prio[i] = t.theta * (e[4] - e[5][0][0] - liq.gas)
        if t.kho and math.isfinite(i_left[j]):
            i_left[j] -= e[1] * pr.pd[i]
        if acc is not None and not t.kho and e[5][1] is not None:
            acc.cur, acc.tok, acc.usd = e[5][1], e[5][2], e[5][3]
    after, bad_debt = fv.settle(sub, p, ran, pr.col, pr.dbt, repaid, seized, capped)
    rows = np.arange(n)
    gross = b_usd - marg[0] - liq.gas
    rec = {
        "col": pr.col, "sold": seized, "debt_repaid_usd": repaid * pr.pd, "seized_usd": np.where(ran, seized * pr.pc, s_usd),
        "bonus_usd": b_usd, "protocol_fee_usd": fee * p[rows, pr.col], "bad_debt_usd": bad_debt,
        "impact_usd": marg[0], "unfilled_usd": marg[1], "skipped_usd": marg[2],
        "profit_usd": gross, "x_frac": xs, "type": np.asarray(tidx, dtype=int),
        "prio_fee_usd": prio, "net_profit_usd": gross - prio,
    }  # fmt: skip
    return after, ran, rec, dust, bad, capx


EVENT_KEYS_V3 = (*rp.EVENT_KEYS_V2, "type", "prio_fee_usd", "net_profit_usd")
INT_KEYS_V3 = (*rp.INT_KEYS, "type")


def auction_order(pr: sz.Prepared, due_types: list[list[int]], types: Sequence[LiqType], liq: Liquidator,
                  acc: _WindowAccept | None, i_left: np.ndarray, dust_shrink: bool = True) -> list[list[int]]:  # fmt: skip
    """§2e: với mỗi dòng, các loại đến hạn xếp theo b_j = θ_j·π_j(x*_j) giảm dần (đồng hạng d_j nhỏ, rồi j).

    b_j tính trên trạng thái ĐẦU block của vị thế và V đầu block (mọi loại thấy cùng trạng thái khi đặt giá);
    loại không có x đạt → b = −∞. Chỉ tính khi ≥ 2 loại đến hạn và có θ > 0 (θ = 0: mọi b = 0)."""
    out = []
    for i, ds in enumerate(due_types):
        bid = dict.fromkeys(ds, 0.0)
        if len(ds) > 1 and any(types[j].theta > 0 for j in ds):
            for j in ds:
                x, e, _, _ = size_one(pr, i, liq, acc, types[j], float(i_left[j]), dust_shrink)
                bid[j] = -math.inf if x is None else types[j].theta * (e[4] - e[5][0][0] - liq.gas)
        out.append(sorted(ds, key=lambda j: (-bid[j], types[j].d, j)))
    return out


def point_v3(b: fv.Batch, price: np.ndarray, ti: int, block: int, due: dict[int, np.ndarray],
             types: Sequence[LiqType], liq: Liquidator, ev: dict[str, list], blocked: np.ndarray, dusty: np.ndarray,
             rstats: dict[str, np.ndarray], win: sz.Window, max_liq: int, dust_shrink: bool = True):  # fmt: skip
    """Làn luật tại thời điểm ``ti`` (block ``block``); ``due`` = {loại j: dòng đến hạn của j}.

    Mỗi vị thế: dãy lượt = các loại theo :func:`auction_order`, mỗi loại ``c`` lượt liên tiếp, cắt ở ``max_liq``.
    Vòng r: mỗi vị thế còn lượt ra lệnh của loại đang tới lượt (thứ tự giữa vị thế như v2, V dùng chung). Lệnh
    chạy mà HF còn < 1 → lượt kế; HF >= 1 → hết; không lệnh (từ chối/bụi/hết vốn) → bỏ các lượt còn lại của loại
    đó, sang loại kế (bên thua không trả phí). Trả ``(từ chối vì lãi, hết vốn KHO, mảng dòng có lệnh chạy)``."""
    rows = np.unique(np.concatenate(list(due.values()))) if due else np.zeros(0, dtype=int)
    executed = np.zeros(0, dtype=int)
    if rows.size == 0:
        return 0, 0, executed
    acc = None if liq.impact is None else _WindowAccept(liq, block, b.coll.shape[1], win, block)
    i_left = np.array([t.cap_usd for t in types], dtype=float)
    due_sets = {j: set(r.tolist()) for j, r in due.items()}
    due_types = [[j for j in sorted(due) if r in due_sets[j]] for r in rows.tolist()]
    if any(len(ds) > 1 for ds in due_types):
        due_types = auction_order(sz.prepare(b.take(rows), price[rows], liq.g), due_types, types, liq, acc, i_left,
                                  dust_shrink)  # fmt: skip
    seqs = [[j for j in ds for _ in range(types[j].c)][:max_liq] for ds in due_types]
    ptr = np.zeros(rows.size, dtype=int)
    active = np.arange(rows.size)
    refused = n_cap = 0
    ex_mask = np.zeros(rows.size, dtype=bool)
    for k in range(1, max_liq + 1):
        if active.size == 0:
            break
        rg = rows[active]
        sub, p_sub = b.take(rg), price[rg]
        hf_before = fv.health_factor(sub, p_sub)
        tidx = np.array([seqs[a][ptr[a]] for a in active], dtype=int)
        after, ran, rec, dust, bad, capx = sized_round_v3(sub, p_sub, liq, acc, types, tidx, i_left, dust_shrink)
        refused += int(bad.sum())
        n_cap += int(capx.sum())
        if bad.any():
            rp._add_refused(rstats, rec, bad)
        blocked[rg[bad]] = True
        blocked[rg[ran | dust]] = False
        dusty[rg[dust]] = True
        dusty[rg[ran | bad]] = False
        hf_after = hf_before
        if ran.any():
            hf_after = fv.health_factor(after, p_sub)
            cnt = int(ran.sum())
            ev["t"].append(np.full(cnt, ti))
            ev["k"].append(np.full(cnt, k))
            ev["pos"].append(rg[ran])
            ev["hf_before"].append(hf_before[ran])
            ev["hf_after"].append(hf_after[ran])
            for key, val in rec.items():
                ev[key].append(val[ran])
            b.put(rg, after)
            ex_mask[active[ran]] = True
        for idx, a in enumerate(active):
            s = seqs[a]
            if ran[idx]:
                ptr[a] = ptr[a] + 1 if hf_after[idx] < 1.0 else len(s)
            else:
                cur = s[ptr[a]]
                while ptr[a] < len(s) and s[ptr[a]] == cur:
                    ptr[a] += 1
        active = np.array([a for a in active if ptr[a] < len(seqs[a])], dtype=int)
    if acc is not None:
        acc.commit()
    return refused, n_cap, rows[ex_mask]


class LaneV3:
    """Làn luật v3: một lịch trễ ``due[j]`` (N,) cho mỗi loại; cửa sổ V chung; lịch tự cứu như v2."""

    def __init__(self, b: fv.Batch, types: Sequence[LiqType], will: np.ndarray, window: int):
        n, n_a = b.n, b.coll.shape[1]
        self.b, self.types = b, list(types)
        self.ev: dict[str, list[np.ndarray]] = {k: [] for k in EVENT_KEYS_V3}
        self.due = np.full((len(types), n), -1)
        self.blocked, self.dusty = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
        self.rstats = rp.new_refused_stats(n_a)
        self.will, self.res = will, rp._Rescue.new(will)
        self.win = sz.Window(n_a, window)
        self.pending: set[int] = set()
        self.refused: list[int] = []
        self.n_cap = 0

    def step(self, price, ti, block, is_event, liq: Liquidator, bor, max_liq, dust_shrink, push) -> np.ndarray:
        """Như ``run_path._Lane.step``; trễ đếm lại: (a) loại đến hạn ở block mà vị thế còn HF < 1 (như v2),
        (b) mọi loại, với vị thế có ≥ 1 lệnh chạy ở block mà còn HF < 1 (§2b)."""
        hf = fv.health_factor(self.b, price)
        if not is_event and block not in self.pending:
            self.refused.append(0)
            return hf
        self.pending.discard(block)

        def later(blk: int) -> None:
            if blk > block:
                self.pending.add(blk)
                push(blk)

        if self.will.any():
            hf = rp._rescue(self.b, price, block, hf, self.res, bor, None, None)
            for a in np.unique(self.res.at[self.res.at > block]):
                later(int(a))
        under = hf < 1.0
        due: dict[int, np.ndarray] = {}
        for j, t in enumerate(self.types):
            if not t.acts:
                continue
            dj = self.due[j]
            dj[under & (dj < 0)] = block + t.d
            r = np.flatnonzero(under & (dj == block))
            dj[dj == block] = -1
            if t.d > 0 and under.any():
                later(block + t.d)
            if r.size:
                due[j] = r
        n_ref, n_cap, ex = point_v3(self.b, price, ti, block, due, self.types, liq, self.ev, self.blocked,
                                    self.dusty, self.rstats, self.win, max_liq, dust_shrink)  # fmt: skip
        self.n_cap += n_cap
        for j, r in due.items():
            t = self.types[j]
            if t.d > 0:
                again = r[fv.health_factor_rows(self.b, price, r) < 1.0]
                if again.size:
                    self.due[j][again] = block + t.d
                    later(block + t.d)
        if ex.size:
            still = ex[fv.health_factor_rows(self.b, price, ex) < 1.0]
            for j, t in enumerate(self.types):
                if still.size and t.acts and t.d > 0:
                    self.due[j][still] = block + t.d
                    later(block + t.d)
        self.refused.append(n_ref)
        return hf


def minimum_liquidator(types: Sequence[LiqType], base: Liquidator) -> Liquidator:
    """Làn tối thiểu (một làn v2): k = min d_j trên loại hành động được; impact của ``base`` nếu có loại DEX
    hành động được, không thì không impact; π, G, g như ``base`` (đề xuất Làm rõ – prereg không nói)."""
    act = [t for t in types if t.acts]
    dex = any(not t.kho for t in act)
    return Liquidator(g=base.g, delay=min(t.d for t in act), min_profit=base.min_profit, gas=base.gas,
                      impact=base.impact if dex else None)  # fmt: skip


@dataclass
class PathRunV3(rp.PathRunV2):
    types: list[LiqType] | None = None
    cap_limited: int = 0  # lượt KHO không ra lệnh vì hết I_j trong block

    def type_share(self) -> dict[str, float]:
        """Thị phần số vụ theo loại (làn luật)."""
        n = len(self.events["pos"])
        cnt = np.bincount(self.events["type"], minlength=len(self.types))
        return {t.name: (float(cnt[j] / n) if n else 0.0) for j, t in enumerate(self.types)}

    def same_block_repeats(self) -> tuple[int, int]:
        """(số cặp (vị thế, block) có ≥ 2 vụ, số vụ lặp = vụ ngoài vụ đầu của mỗi cặp)."""
        e = self.events
        if len(e["pos"]) == 0:
            return 0, 0
        _, cnt = np.unique(np.stack([e["pos"], self.blocks[e["t"]]]), axis=1, return_counts=True)
        return int((cnt >= 2).sum()), int((cnt[cnt >= 2] - 1).sum())


def _events_v3(ev: dict[str, list[np.ndarray]]) -> dict[str, np.ndarray]:
    return {k: (np.concatenate(v) if v else np.zeros(0)).astype(int if k in INT_KEYS_V3 else float)
            for k, v in ev.items()}  # fmt: skip


def run_path_v3(batch: fv.Batch, price0: np.ndarray, blocks: np.ndarray, ratios: np.ndarray, *,
                types: Sequence[LiqType], liquidator: Liquidator | None = None,
                min_liquidator: Liquidator | None = None, borrower: rp.Borrower | None = None,
                rng: np.random.Generator | None = None, with_minimum: bool = True,
                max_liq_per_point: int = rp.MAX_LIQ_PER_POINT, dust_shrink: bool = True, window: int = 25,
                end_block: int | None = None) -> PathRunV3:  # fmt: skip
    """Đường v3 (prereg v3 §2) theo thời gian sự kiện như ``run_path_v2``.

    ``liquidator`` = tham số chung (g, π = ``min_profit``, G = ``gas``, hook impact λ dùng cho mọi loại DEX);
    ``liquidator.delay`` bỏ qua (thay bằng d_j). Đường tối thiểu = một làn v2 với ``min_liquidator`` (mặc định
    :func:`minimum_liquidator`). Thời điểm đánh giá = E ∪ ⋃_j (E + d_j) ∪ (E + k_min) ∪ lịch đếm lại/tự cứu."""
    import heapq

    liq = liquidator or Liquidator()
    mliq = (min_liquidator or minimum_liquidator(types, liq)) if with_minimum else None
    bor = borrower or rp.Borrower()
    E = np.asarray(blocks, dtype=np.int64)
    end = int(E[-1]) if end_block is None else int(end_block)
    will = np.zeros(batch.n, dtype=bool) if bor.p <= 0 else rng.random(batch.n) < bor.p
    lane = LaneV3(batch.copy(), types, will, window)
    mlane = rp._Lane(batch.copy(), True, will, window) if with_minimum else None
    e_set = set(E.tolist())
    delays = {t.d for t in types if t.acts} | ({mliq.delay} if with_minimum else set())
    heap = sorted(e_set | {int(e) + d for e in E for d in delays})
    heapq.heapify(heap)
    seen: set[int] = set()
    times, hf_series = [], []
    price = price0 * ratios[0]
    while heap:
        blk = heapq.heappop(heap)
        if blk in seen or blk > end:
            continue
        seen.add(blk)
        ti = len(times)
        times.append(blk)
        j = max(int(np.searchsorted(E, blk, side="right")) - 1, 0)
        price = price0 * ratios[j]
        ev_now = blk in e_set
        push = lambda x: heapq.heappush(heap, x)
        hf_series.append(lane.step(price, ti, blk, ev_now, liq, bor, max_liq_per_point, dust_shrink, push))
        if mlane is not None:
            mlane.step(price, ti, blk, ev_now, mliq, bor, max_liq_per_point, True, dust_shrink, push)
    r, m = lane, mlane
    t_arr = np.array(times, dtype=np.int64)
    return PathRunV3(
        hf=np.array(hf_series), events=_events_v3(r.ev), final=r.b,
        min_events=rp._events(m.ev) if m else None, min_final=m.b if m else None,
        topup_usd=r.res.usd, min_topup_usd=m.res.usd if m else None,
        hanging_debt_usd=rp._hanging(r.b, price, r.blocked),
        min_hanging_debt_usd=rp._hanging(m.b, price, m.blocked) if m else None,
        refused=np.array(r.refused, dtype=int), min_refused=np.array(m.refused, dtype=int) if m else None,
        dust_debt_usd=rp._hanging(r.b, price, r.dusty),
        min_dust_debt_usd=rp._hanging(m.b, price, m.dusty) if m else None,
        refused_by_asset=r.rstats, min_refused_by_asset=m.rstats if m else None,
        blocks=t_arr, is_event=np.isin(t_arr, E), types=list(types), cap_limited=r.n_cap,
    )  # fmt: skip
