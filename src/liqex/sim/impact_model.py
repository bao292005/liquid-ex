"""Uniswap v3 price impact of the liquidator's sales in one grid step (prereg §4, §6 λ), offline.

Data of one era: ``sim_uni_chosen.json`` (one pool per pair), ``sim_uni_state_{era}.npz`` (price + in-range
``L`` at every grid point) and ``sim_uni_ticks_{era}.npz`` (``liquidityNet`` every 12 points). At grid point
``t`` a swap starts from the pool state at ``t`` and crosses ticks of the latest profile at or before ``t``.
λ multiplies both the in-range ``L`` and every ``liquidityNet``.

Routes end in USDC: a pair X/USDC is one hop (WETH, cbBTC); a pair X/WETH is X -> WETH, then WETH -> USDC in
the chosen WETH/USDC pool. All WETH reaching WETH/USDC in the step (sold directly + hop-1 outputs) goes in
ONE swap, each contributor getting the same average price. Recovery of a hop ``rho = out / (amount_in ·
mid price)``; a route recovers ``rho1 · rho2`` (= multiplying ``1 - impact`` per hop, unfilled part
included) and costs ``usd · (1 - rho)``.

Unfilled (prereg "Làm rõ" 2026-11-18): input that would push the price past the profile's covered range
(±10% words), or past the last known liquidity, is lost entirely; a swap starting outside the covered
range is all unfilled. USDC itself needs no swap (cost 0, not skipped). Any other asset without a route
(stables other than USDC, assets without a pool) costs 0 and its USD goes to ``skipped``. WETH/USDT is
chosen but unused (routes all end in USDC).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from liqex.sim.uni_impact import Q96, swap_exact_in

DATA = Path(__file__).resolve().parents[3] / "data"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
CBBTC = "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf"
WALL = 1e300  # liquidityNet of the sentinel ticks at the edges of the covered range
# Prereg "Lệch prereg" 2026-11-20: research default = cbBTC has no route (both cbBTC/USDC v3 pools are thin,
# real liquidators sold elsewhere) -> impact 0, value counted as skipped. ``no_route=()`` = original §4.
NO_ROUTE_RESEARCH: tuple[str, ...] = (CBBTC,)
NO_ROUTE_PREREG_S4: tuple[str, ...] = ()


@dataclass(frozen=True)
class Pool:
    pair: str
    fee: int
    token0: str
    token1: str
    decimals0: int
    decimals1: int
    state_row: int
    tick_col: int


@dataclass
class StepImpact:
    """Per asset (address lower-case -> USD): cost, unfilled part of the cost, skipped value."""

    cost: dict[str, float]
    unfilled: dict[str, float]
    skipped: dict[str, float]


class UniImpact:
    def __init__(self, era: str, data_dir: Path = DATA, no_route: tuple[str, ...] = NO_ROUTE_RESEARCH):
        """``no_route``: assets treated as having no Uniswap route (cost 0, USD -> skipped)."""
        self.no_route = tuple(a.lower() for a in no_route)
        chosen = json.loads((data_dir / "sim_uni_chosen.json").read_text())["pairs"]
        self.state = dict(np.load(data_dir / f"sim_uni_state_{era}.npz"))
        self.ticks = dict(np.load(data_dir / f"sim_uni_ticks_{era}.npz"))
        srow = {str(a).lower(): i for i, a in enumerate(self.state["pool"])}
        tcol = {str(a).lower(): i for i, a in enumerate(self.ticks["pool"])}
        self.pools: dict[str, Pool] = {}
        for c in chosen.values():
            a = c["pool"].lower()
            if a in srow and a in tcol:  # pool valid in this era
                self.pools[c["pair"]] = Pool(c["pair"], int(c["fee"]), c["token0"].lower(), c["token1"].lower(),
                                             int(c["decimals0"]), int(c["decimals1"]), srow[a], tcol[a])  # fmt: skip
        self.usdc_pool = next((p for p in self.pools.values() if {p.token0, p.token1} == {WETH, USDC}), None)
        self.routes: dict[str, Pool] = {}  # asset -> first-hop pool (to USDC or to WETH)
        for p in self.pools.values():
            pair = {p.token0, p.token1}
            if USDC in pair:
                self.routes[(pair - {USDC}).pop()] = p
            elif WETH in pair and not pair & {"0xdac17f958d2ee523a2206206994597c13d831ec7"}:  # not WETH/USDT
                self.routes[(pair - {WETH}).pop()] = p
        for a in self.no_route:
            self.routes.pop(a, None)
        self._prof: dict[tuple[int, int], tuple] = {}

    def decimals(self, asset: str) -> int:
        p = self.routes[asset]
        return p.decimals0 if p.token0 == asset else p.decimals1

    def _profile(self, m: int, p: Pool):
        key = (m, p.tick_col)
        if key not in self._prof:
            z, j = self.ticks, p.tick_col
            t = z["tick"][z["start"][m, j] : z["stop"][m, j]].astype(np.int64)
            n = z["net"][z["start"][m, j] : z["stop"][m, j]].astype(np.float64)
            lo, hi = int(z["cover_lo"][m, j]), int(z["cover_hi"][m, j])
            keep = t != lo
            t = np.concatenate([[lo], t[keep], [hi + 1]])
            n = np.concatenate([[WALL], n[keep], [-WALL]])  # crossing either edge empties the range
            order = np.argsort(t, kind="stable")
            self._prof[key] = (t[order], n[order], lo, hi)
        return self._prof[key]

    def swap(self, p: Pool, t: int, sell: str, amount_raw: float, lam: float) -> tuple[float, float]:
        """Sell ``amount_raw`` of ``sell`` at grid point ``t``: ``(rho recovery, unfilled fraction)``."""
        if amount_raw <= 0:
            return 1.0, 0.0
        zfo = sell == p.token0
        m = int(np.searchsorted(self.ticks["mark_idx"], t, side="right")) - 1
        ticks, nets, lo, hi = self._profile(m, p)
        st, r = self.state, p.state_row
        tick = int(st["tick"][r, t])
        if not lo <= tick <= hi:
            return 0.0, 1.0
        sp = float(st["sqrt_price_x96"][r, t])
        scaled = nets.copy()
        real = np.abs(nets) != WALL
        scaled[real] *= lam
        res = swap_exact_in(zfo, amount_raw, sp, lam * float(st["liquidity"][r, t]), tick, p.fee,
                            ticks, scaled, lo, hi)  # fmt: skip
        mid = (sp / Q96) ** 2 if zfo else (Q96 / sp) ** 2  # raw out per raw in
        return res["out"] / (amount_raw * mid), res["unfilled"] / amount_raw

    def impact(self, t: int, sells: dict[str, tuple[float, float]], lam: float = 1.0) -> StepImpact:
        """``sells`` = {asset: (token amount, USD)} sold in the step at grid point ``t``."""
        out = StepImpact({}, {}, {})
        rho1: dict[str, tuple[float, float]] = {}  # asset -> (rho, unfilled) of hop 1 (WETH route only)
        weth_in = 0.0  # raw WETH into WETH/USDC
        for a, (tok, usd) in sells.items():
            out.cost[a], out.unfilled[a], out.skipped[a] = 0.0, 0.0, 0.0
            if a == USDC or usd <= 0:
                continue
            p = self.routes.get(a)
            if p is None or (USDC not in (p.token0, p.token1) and self.usdc_pool is None):
                out.skipped[a] = usd
                continue
            raw = tok * 10.0 ** self.decimals(a)
            if a == WETH:
                weth_in += raw
                continue
            rho, u = self.swap(p, t, a, raw, lam)
            if USDC in (p.token0, p.token1):
                out.cost[a], out.unfilled[a] = usd * (1 - rho), usd * u
            else:
                rho1[a] = (rho, u)
                weth_in += rho * raw * self._mid_raw(p, t, a)
        if weth_in > 0:
            rho2, u2 = self.swap(self.usdc_pool, t, WETH, weth_in, lam)
            for a, (tok, usd) in sells.items():
                if a == WETH and usd > 0:
                    out.cost[a], out.unfilled[a] = usd * (1 - rho2), usd * u2
                elif a in rho1:
                    r1, u1 = rho1[a]
                    out.cost[a], out.unfilled[a] = usd * (1 - r1 * rho2), usd * (u1 + r1 * u2)
        return out

    def for_assets(self, assets, lam: float = 1.0) -> ColumnImpact:
        return ColumnImpact(self, tuple(a.lower() for a in assets), lam)

    def _mid_raw(self, p: Pool, t: int, sell: str) -> float:
        sp = float(self.state["sqrt_price_x96"][p.state_row, t]) / Q96
        return sp * sp if sell == p.token0 else 1.0 / (sp * sp)


@dataclass(frozen=True)
class ColumnImpact:
    """:class:`UniImpact` bound to a batch's asset columns and a depth λ: the ``Liquidator.impact`` hook.

    ``(t, tokens (A,), usd (A,)) -> (cost, unfilled, skipped)``, USD arrays (A,) for one step.
    """

    model: UniImpact
    assets: tuple[str, ...]
    lam: float = 1.0

    def __call__(self, t: int, tokens: np.ndarray, usd: np.ndarray):
        live = np.flatnonzero(usd > 0)
        r = self.model.impact(t, {self.assets[j]: (float(tokens[j]), float(usd[j])) for j in live}, self.lam)
        out = np.zeros((3, len(self.assets)))
        for j in live:
            a = self.assets[j]
            out[:, j] = r.cost[a], r.unfilled[a], r.skipped[a]
        return out[0], out[1], out[2]


class BlockUniImpact(UniImpact):
    """:class:`UniImpact` theo BLOCK (prereg v2 §3d): ``t`` truyền vào là số block ``b`` trong ``[start, end]``.

    Trạng thái pool tại b = sau swap cuối có block < b (``data/sim_uni_swaps.csv``; chưa có swap → trạng thái
    đầu đợt ``sim_uni_init.json``); hồ sơ tick = hồ sơ mỗi giờ mới nhất có block điểm lưới <= b (như v1).
    """

    def __init__(self, era: str, start: int, end: int, data_dir: Path = DATA,
                 no_route: tuple[str, ...] = NO_ROUTE_RESEARCH):  # fmt: skip
        from liqex.sim import uni_state

        super().__init__(era, data_dir, no_route)
        self.start = int(start)
        blocks = np.arange(self.start, int(end) + 1, dtype=np.int64)
        swaps = uni_state.load_swaps_csv(data_dir / "sim_uni_swaps.csv")
        init = {k.lower(): v for k, v in json.loads((data_dir / "sim_uni_init.json").read_text())[era]["pools"].items()}
        cols: dict[str, list] = {k: [] for k in ("sqrt_price_x96", "liquidity", "tick")}
        for pool in self.state["pool"]:
            a = str(pool).lower()
            s = swaps.get(a)
            if s is not None:
                m = (s.blocks >= self.start) & (s.blocks <= end)
                s = uni_state.PoolSwaps(s.blocks[m], s.sqrt_price_x96[m], s.liquidity[m], s.tick[m])
            r = init[a]
            ini = uni_state.InitState(int(r["sqrt_price_x96"]), int(r["liquidity"]), r["tick"])
            st = uni_state.state_series(s, ini, blocks - 1, self.start)  # block <= b − 1 ⇔ < b
            for k, col in cols.items():
                col.append(st[k])
        grid = self.state["blocks"]
        self.grid_state = self.state
        self.state = {**self.state, "blocks": blocks, **{k: np.vstack(v) for k, v in cols.items()}}
        self.ticks = {**self.ticks, "mark_idx": grid[self.ticks["mark_idx"]] - self.start}

    def impact(self, t: int, sells: dict[str, tuple[float, float]], lam: float = 1.0) -> StepImpact:
        return super().impact(int(t) - self.start, sells, lam)
