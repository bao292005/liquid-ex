"""Đường giá theo sự kiện oracle (prereg v2 §3a–c).

Từ ``data/sim_oracle_updates.csv`` (log BigQuery) và cây nguồn ``data/sim_oracle_sources.json`` dựng,
mỗi đợt, chuỗi (block, giá AaveOracle mọi tài sản) tại mọi block mà giá TRÔNG THẤY của ≥ 1 tài sản đổi.

Giá trông thấy của một aggregator ở cuối block b = answer của round lớn nhất đã "hiện" ở b:
- aggregator thường (OCR1/OCR2): round hiện ngay ở block có ``AnswerUpdated``;
- DualAggregator (SVR): round do SVR gửi (``SecondaryRoundIdUpdated`` cùng tx) hiện ngay; round primary
  hiện ở block sớm nhất trong (block có ``SecondaryRoundIdUpdated`` của round đó, block đầu tiên có
  ``timestamp − t_primary > cutoff``). ``cutoff`` suy từ dữ liệu (so với đường v1), xem ``svr_rule``.
"""

from __future__ import annotations

import csv
import datetime as dt
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from liqex.sim import oracle_sources as osrc

UPDATES_FILE = Path(__file__).resolve().parents[3] / "data" / "sim_oracle_updates.csv"
SLOT = 12  # giây mỗi slot Ethereum

ANSWER_UPDATED = "0x0559884fd3a460db3073b7fc896cc77986f16e378210ded43186175bf646fc5f"
NEW_TRANSMISSION = "0xc797025feeeaf2cd924c99e9205acb8ec04d5cad21c41ce637a38fb6dee6016a"
T0_SECONDARY = "0x8d530b9d"  # SecondaryRoundIdUpdated(uint32 indexed secondaryRoundId)
T0_PRIMARY_UNLOCKED = "0xda243568"  # PrimaryFeedUnlocked(uint32 indexed primaryRoundId)
T0_ASSET_SOURCE = "0x22c5b7b2"  # AssetSourceUpdated(address indexed asset, address indexed source)


def int256(word: str) -> int:
    x = int(word, 16)
    return x - (1 << 256) if x >= 1 << 255 else x


def _ts(s: str) -> int:
    return int(dt.datetime.fromisoformat(s).timestamp())


@dataclass
class Round:
    rid: int
    block: int
    ts: int
    answer: int
    tx: str
    log_index: int
    updated_at: int
    sec_block: int | None = None  # block SecondaryRoundIdUpdated đầu tiên của round
    sec_same_tx: bool = False
    unlock_block: int | None = None  # block PrimaryFeedUnlocked đầu tiên


@dataclass
class ScenarioLogs:
    scenario: str
    rounds: dict[str, list[Round]] = field(default_factory=dict)  # aggregator -> round theo rid
    dual: set[str] = field(default_factory=set)  # aggregator có log SVR
    source_updates: list[tuple[int, str, str]] = field(default_factory=list)  # (block, asset, source)
    clock: dict[int, int] = field(default_factory=dict)  # block -> timestamp (block có log)


def read_logs(scenario: str, file: Path = UPDATES_FILE) -> ScenarioLogs:
    out = ScenarioLogs(scenario)
    rounds: dict[str, dict[int, Round]] = defaultdict(dict)
    sec: dict[tuple[str, int], tuple[int, str]] = {}
    unl: dict[tuple[str, int], int] = {}
    with open(file, newline="") as f:
        for r in csv.DictReader(f):
            if r["scenario"] != scenario:
                continue
            addr, b, ts = r["address"].lower(), int(r["block_number"]), _ts(r["block_timestamp"])
            out.clock[b] = ts
            t0 = r["topic0"].lower()
            if t0 == ANSWER_UPDATED:
                rid = int(r["topic2"], 16)
                rounds[addr][rid] = Round(rid, b, ts, int256(r["topic1"]), r["transaction_hash"],
                                          int(r["log_index"]), int(r["data_head"], 16))
            elif t0.startswith(T0_SECONDARY):
                out.dual.add(addr)
                sec.setdefault((addr, int(r["topic1"], 16)), (b, r["transaction_hash"]))
            elif t0.startswith(T0_PRIMARY_UNLOCKED):
                out.dual.add(addr)
                unl.setdefault((addr, int(r["topic1"], 16)), b)
            elif t0.startswith(T0_ASSET_SOURCE):
                out.source_updates.append(
                    (b, "0x" + r["topic1"][-40:].lower(), "0x" + r["topic2"][-40:].lower()))
    for addr, rs in rounds.items():
        for rid, rd in rs.items():
            if (addr, rid) in sec:
                rd.sec_block, tx = sec[addr, rid]
                rd.sec_same_tx = tx == rd.tx
            rd.unlock_block = unl.get((addr, rid))
        out.rounds[addr] = [rs[k] for k in sorted(rs)]
    out.source_updates.sort()
    return out


class Clock:
    """Cận timestamp của block bất kỳ từ các block đã biết (slot 12 s, có thể có slot trống)."""

    def __init__(self, known: dict[int, int]):
        self.blocks = sorted(known)
        self.ts = [known[b] for b in self.blocks]

    def bounds(self, b: int) -> tuple[int | None, int | None]:
        """(cận dưới, cận trên) của timestamp block b; bằng nhau khi biết chính xác."""
        i = bisect_right(self.blocks, b) - 1
        lo = self.ts[i] + SLOT * (b - self.blocks[i]) if i >= 0 else None
        j = bisect_left(self.blocks, b)
        hi = self.ts[j] - SLOT * (self.blocks[j] - b) if j < len(self.blocks) else None
        return lo, hi

    def first_after(self, b0: int, t: int) -> tuple[int, int]:
        """Block đầu tiên > b0 có timestamp > t: (ước lượng = giả định không slot trống từ block
        đã biết gần nhất phía dưới, sớm nhất có thể theo cận trên)."""
        b = b0 + 1
        while True:
            lo, hi = self.bounds(b)
            if lo is not None and lo > t:
                late = b
                break
            b += 1
        b = b0 + 1
        while True:
            lo, hi = self.bounds(b)
            if hi is None or hi > t or b == late:
                return late, b
            b += 1


@dataclass(frozen=True)
class SvrRule:
    """Quy tắc hiện round primary của DualAggregator. ``cutoff=None`` = bỏ quy tắc (hiện ngay)."""

    cutoff: int | None = 60
    strict: bool = True  # hiện khi ts − t_primary > cutoff (False: ≥)


def visible_block(rd: Round, dual: bool, clock: Clock, rule: SvrRule) -> tuple[int, bool]:
    """(block round hiện trên proxy, có mơ hồ do slot trống không)."""
    if not dual or rule.cutoff is None or rd.sec_same_tx:
        return rd.block, False
    t = rd.ts + rule.cutoff - (0 if rule.strict else 1)
    late, early = clock.first_after(rd.block, t)
    if rd.sec_block is not None and rd.sec_block <= early:
        return rd.sec_block, False
    if rd.sec_block is not None and rd.sec_block < late:
        return rd.sec_block, True
    return late, late != early


def answer_steps(rounds: list[Round], dual: bool, clock: Clock, rule: SvrRule,
                 initial: int | None) -> tuple[list[int], list[int], int]:
    """Hàm bậc thang answer trông thấy: (blocks tăng dần, answers, số round mơ hồ).

    Trông thấy ở b = answer của round có rid lớn nhất đã hiện ở b (round nhỏ hơn hiện muộn không
    làm giá lùi lại). ``initial`` = answer trước round đầu trong log (đọc ở block đầu cửa sổ).
    """
    vis = []
    ambiguous = 0
    for rd in rounds:
        b, amb = visible_block(rd, dual, clock, rule)
        ambiguous += amb
        vis.append((b, rd.rid, rd.answer))
    vis.sort()
    blocks: list[int] = []
    answers: list[int] = []
    best = -1
    cur = initial
    for b, rid, ans in vis:
        if rid <= best:
            continue
        best = rid
        if ans == cur:
            continue
        if blocks and blocks[-1] == b:
            answers[-1] = ans
        else:
            blocks.append(b)
            answers.append(ans)
        cur = ans
    return blocks, answers, ambiguous


def value_at(blocks: list[int], values: list[int], initial: int | None, b: int) -> int | None:
    i = bisect_right(blocks, b) - 1
    return values[i] if i >= 0 else initial


# ---------------------------------------------------------------- giá từng tài sản

def initial_answers(node: dict, out: dict[str, int] | None = None) -> dict[str, int]:
    """aggregator -> ``latestAnswer()`` của proxy đọc lúc dựng cây (block đầu/cuối cửa sổ)."""
    out = {} if out is None else out
    if node["kind"] == "chainlink_proxy":
        out.setdefault(node["aggregator"], int(node["probes"]["latestAnswer()"]))
    for c in node["children"].values():
        initial_answers(c, out)
    return out


@dataclass
class Segment:
    start: int  # block đầu tiên nguồn này có hiệu lực (cuối block)
    tree: dict
    group: str


@dataclass
class AssetSeries:
    asset: str
    symbol: str
    groups: list[str]
    blocks: list[int]  # block > start có giá đổi (bậc thang); rỗng với nhóm D
    values: list[int]
    initial: int  # giá cuối block start
    interp: tuple[list[int], list[int]] | None = None  # nhóm D: (lưới v1, giá v1)
    ratio_jumps: list[tuple[int, float]] = field(default_factory=list)  # nhóm C: (điểm lưới, ΔR/R)
    notes: list[str] = field(default_factory=list)

    def at(self, b: int) -> int:
        if self.interp is not None:
            g, v = self.interp
            i = min(max(bisect_right(g, b) - 1, 0), len(g) - 2)
            return v[i] + (v[i + 1] - v[i]) * (b - g[i]) // (g[i + 1] - g[i])
        return value_at(self.blocks, self.values, self.initial, b)


def segments(asset: str, info: dict, start: int, source_updates: list[tuple[int, str, str]]) -> list[Segment]:
    segs = [Segment(start, info["tree_start"], info["group"])]
    if info.get("tree_end") and info["source_end"] != info["source_start"]:
        hits = [b for b, a, s in source_updates if a == asset.lower() and s == info["source_end"]]
        if not hits:
            raise ValueError(f"{info['symbol']}: đổi nguồn nhưng không có AssetSourceUpdated")
        segs.append(Segment(hits[0], info["tree_end"], info["group_end"] or info["group"]))
    return segs


@dataclass
class Context:
    """Một đợt: log đã giải mã, đồng hồ, quy tắc SVR, đáp án ban đầu, lưới v1."""

    logs: ScenarioLogs
    start: int
    rule: SvrRule
    grid: list[int]
    init: dict[str, int]  # aggregator -> answer ở block start
    clock: Clock = field(init=False)
    steps: dict[str, tuple[list[int], list[int]]] = field(default_factory=dict)
    ambiguous: dict[str, int] = field(default_factory=dict)
    ratios: dict[str, tuple[list[int], list[int]]] = field(default_factory=dict)  # adapter -> (lưới, R)

    def ratios_at(self, b: int) -> dict[str, int]:
        out = {}
        for adapter, (gs, rs) in self.ratios.items():
            out[adapter] = rs[max(bisect_right(gs, b) - 1, 0)]
        return out

    def __post_init__(self):
        self.clock = Clock(self.logs.clock)

    def agg_steps(self, agg: str, fallback: int | None = None) -> tuple[list[int], list[int], int]:
        init = self.init.get(agg, fallback)
        if agg not in self.steps:
            bl, an, amb = answer_steps(self.logs.rounds.get(agg, []), agg in self.logs.dual,
                                       self.clock, self.rule, init)
            self.steps[agg] = (bl, an)
            self.ambiguous[agg] = amb
        bl, an = self.steps[agg]
        return bl, an, init

    def answer(self, agg: str, b: int) -> int:
        bl, an, init = self.agg_steps(agg)
        return value_at(bl, an, init, b)


def _seg_blocks(ctx: Context, aggs: list[str], lo: int, hi: int | None) -> list[int]:
    out = {lo}
    for a in aggs:
        out.update(b for b in ctx.agg_steps(a)[0] if b > lo and (hi is None or b < hi))
    return sorted(out)


def build_asset(ctx: Context, asset: str, info: dict, v1: list[int] | None) -> AssetSeries:
    segs = segments(asset, info, ctx.start, ctx.logs.source_updates)
    s = AssetSeries(asset, info["symbol"], [g.group for g in segs], [], [], 0)
    if any(g.group == "D" for g in segs):
        if len(segs) > 1 or v1 is None:
            raise ValueError(f"{s.symbol}: nhóm D cần một nguồn và đường v1")
        s.interp = (ctx.grid, v1)
        s.initial = v1[0]
        return s
    points: list[tuple[int, int]] = []
    for k, seg in enumerate(segs):
        hi = segs[k + 1].start if k + 1 < len(segs) else None
        aggs = osrc.aggregators(seg.tree)
        for a, x in initial_answers(seg.tree).items():
            if a not in ctx.init:
                ctx.init[a] = x
                s.notes.append(f"answer đầu của {a[:10]} lấy từ probe cây cuối")
        if seg.group == "E":
            points.append((seg.start, int(seg.tree["probes"]["latestAnswer()"])))
        elif seg.group in ("A", "B"):
            points += [(b, osrc.price(seg.tree, {a: ctx.answer(a, b) for a in aggs}))
                       for b in _seg_blocks(ctx, aggs, seg.start, hi)]
        elif seg.group == "C":
            points += _group_c(ctx, s, seg.tree, seg.start, hi, v1)
        else:
            raise ValueError(f"{s.symbol}: nhóm {seg.group} không hỗ trợ")
    s.initial = points[0][1]
    for b, p in points[1:]:
        if p != (s.values[-1] if s.values else s.initial):
            s.blocks.append(b)
            s.values.append(p)
    return s


def capo_depth(node: dict) -> int:
    return (node["kind"] == "capo_ratio") + max((capo_depth(c) for c in node["children"].values()), default=0)


def _group_c(ctx: Context, s: AssetSeries, tree: dict, lo: int, hi: int | None,
             v1: list[int] | None) -> list[tuple[int, int]]:
    """Nhóm C: công thức cây (``capo_ratio``: floor(gốc × R / 10^RATIO_DECIMALS)), R của adapter
    trên cùng lấy từ v1 tại điểm lưới, hằng giữa hai điểm lưới (prereg §3b). R adapter lồng bên
    trong (tETH → wstETH) lấy từ tài sản của adapter đó (dựng trước). Ở mỗi điểm lưới giữ R cũ nếu
    vẫn tái tạo đúng giá v1; không thì nhảy tới giữa khoảng R hợp lệ."""
    if tree["kind"] != "capo_ratio" or v1 is None:
        raise ValueError(f"{s.symbol}: nhóm C cần adapter capo_ratio trên cùng và đường v1")
    top = tree["address"]
    base_node = tree["children"]["BASE_TO_USD_AGGREGATOR()"]
    scale = 10 ** int(tree["probes"]["RATIO_DECIMALS()"])
    aggs = osrc.aggregators(tree)
    gs: list[int] = []
    groups: list[list] = []  # [lo, hi, số điểm lưới] – giao các khoảng R hợp lệ của một đoạn
    for g, p in zip(ctx.grid, v1):
        if g < lo or (hi is not None and g >= hi):
            continue
        base = osrc.price(base_node, {a: ctx.answer(a, g) for a in aggs}, ctx.ratios_at(g))
        r_lo, r_hi = -(-p * scale // base), -(-(p + 1) * scale // base) - 1
        gs.append(g)
        if groups and max(groups[-1][0], r_lo) <= min(groups[-1][1], r_hi):
            groups[-1][0] = max(groups[-1][0], r_lo)
            groups[-1][1] = min(groups[-1][1], r_hi)
            groups[-1][2] += 1
        else:
            groups.append([r_lo, r_hi, 1])
    rs: list[int] = []
    for k, (r_lo, r_hi, n) in enumerate(groups):
        r = (r_lo + r_hi) // 2
        if k:
            s.ratio_jumps.append((gs[len(rs)], (r - rs[-1]) / rs[-1]))
        rs += [r] * n
    ctx.ratios[top] = (gs, rs)
    blocks = sorted(set(_seg_blocks(ctx, aggs, lo, hi)) | set(gs))
    return [(b, osrc.price(tree, {a: ctx.answer(a, b) for a in aggs}, ctx.ratios_at(b))) for b in blocks]


# ---------------------------------------------------------------- cả đợt
@dataclass
class EventPath:
    scenario: str
    start: int
    end: int
    assets: list[str]
    symbols: list[str]
    groups: list[str]  # nhóm theo đoạn nguồn, nối bằng ">" (vd "A>E")
    blocks: list[int]  # start + mọi block sự kiện E (tăng dần)
    prices: list[list[int]]  # [block][tài sản], 8 số lẻ USD, giá cuối block


def build_series(scenario_src: dict, start: int, grid: list[int], v1: dict[str, list[int]],
                 logs: ScenarioLogs, rule: SvrRule) -> tuple[Context, dict[str, AssetSeries]]:
    init: dict[str, int] = {}
    for info in scenario_src["assets"].values():
        initial_answers(info["tree_start"], init)
    ctx = Context(logs, start, rule, grid, init)
    items = scenario_src["assets"].items()
    order = sorted(items, key=lambda kv: capo_depth(kv[1]["tree_start"]))  # adapter lồng: trong trước
    built = {a: build_asset(ctx, a, info, v1.get(a)) for a, info in order}
    return ctx, {a: built[a] for a, _ in items}


def event_path(scenario: str, start: int, end: int, series: dict[str, AssetSeries],
               relevant: set[str] | None = None) -> EventPath:
    """E = block (start, end] mà giá bậc thang (A/B/C/E) của ≥ 1 tài sản liên quan đổi."""
    keep = [a for a in series if relevant is None or a.lower() in relevant]
    ev = sorted({b for a in keep if series[a].interp is None for b in series[a].blocks if start < b <= end})
    rows = [start] + ev
    return EventPath(scenario, start, end, keep, [series[a].symbol for a in keep],
                     [">".join(series[a].groups) for a in keep], rows,
                     [[series[a].at(b) for a in keep] for b in rows])


@dataclass
class CheckRow:
    symbol: str
    group: str
    pairs: int
    mismatched: int  # |chênh| > tol
    max_diff: int
    changed_points: int  # điểm lưới v1 đổi giá
    uncovered: int  # trong đó không có sự kiện của tài sản trong (b − step, b]
    ratio_jumps: int  # mọi lần đổi R (kể cả chỉ do làm tròn lồng nhau, |ΔR/R| ~ 1e-12)
    ratio_jumps_big: int  # |ΔR/R| > RATIO_JUMP_TOL: đổi tỷ giá thật (hoặc feed gốc sai)
    ratio_jump_max: float


RATIO_JUMP_TOL = 1e-9


def check(s: AssetSeries, grid: list[int], v1: list[int], step: int = 25, tol: int = 1) -> CheckRow:
    """Kiểm chứng §3c: P_sự kiện(b) vs P_v1(b) ở mọi điểm lưới + đủ sự kiện."""
    diffs = [abs(s.at(g) - p) for g, p in zip(grid, v1)]
    changed = [g for i, g in enumerate(grid) if i and v1[i] != v1[i - 1]]
    uncovered = 0
    if s.interp is None:
        for g in changed:
            i = bisect_right(s.blocks, g) - 1
            uncovered += not (i >= 0 and s.blocks[i] > g - step)
    return CheckRow(s.symbol, ">".join(s.groups), len(diffs), sum(d > tol for d in diffs),
                    max(diffs, default=0), len(changed), uncovered, len(s.ratio_jumps),
                    sum(abs(r) > RATIO_JUMP_TOL for _, r in s.ratio_jumps),
                    max((abs(r) for _, r in s.ratio_jumps), default=0.0))


def save_npz(path: EventPath, file: Path, **meta) -> Path:
    import numpy as np

    np.savez_compressed(
        file, blocks=np.array(path.blocks, dtype=np.int64),
        prices=np.array(path.prices, dtype=np.int64), assets=np.array(path.assets),
        symbols=np.array(path.symbols), groups=np.array(path.groups),
        start=path.start, end=path.end, **meta)
    return file
