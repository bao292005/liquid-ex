"""Walk N positions along one price path with the fast V3 rules (mirror of ``stress.run_v3``).

At grid point ``t`` every asset is priced ``price0 * P_t / P_0`` (``ratios[t]``; 1 where the
path has no usable series, as ``stress._price_at``). While HF < 1 a position is liquidated with
``debt_to_cover = g x max`` at most ``max_liq_per_point`` times; a call that would not run
(no pair, nothing to repay, ``MustNotLeaveDust``) ends that position's turn at this point. Only
balances carry to the next point.

Minimum path (prereg §5): a second copy of the batch walks the same prices, but every
liquidation repays only ``fast_min.minimum_liquidation`` of the state just before it (HF back
to 1.0, close factor and dust rule ignored, bad debt burned as in ``apply_liquidation``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from liqex.ingest.price_path import PricePath
from liqex.sim import fast_min as fm
from liqex.sim import fast_v3 as fv
from liqex.sim import sizing as sz
from liqex.sim.agents import Borrower, Liquidator, keep_rows, top_up

MAX_LIQ_PER_POINT = 20  # stress.MAX_LIQ_PER_POINT
# The float minimum lands on HF = 1 up to rounding (the wei one on the first unit >= 1): on the
# minimum path a position counts as liquidatable only below 1 - MIN_HF_EPS.
MIN_HF_EPS = 1e-9


def path_ratios(path: PricePath, assets: Sequence[str]) -> np.ndarray:
    """``(T, A)`` array ``P_t / P_0`` per asset column; 1.0 for an asset without a usable path."""
    out = np.ones((path.n_points, len(assets)))
    for j, addr in enumerate(assets):
        a = path.asset(addr)
        if a is None or not a.prices or int(a.prices[0]) == 0:
            continue
        p = np.array([float(int(x)) for x in a.prices[: path.n_points]])
        out[:, j] = p / p[0]
    return out


EVENT_KEYS = ("t", "k", "pos", "col", "sold", "debt_repaid_usd", "seized_usd", "bonus_usd",
              "protocol_fee_usd", "bad_debt_usd", "impact_usd", "unfilled_usd", "skipped_usd",
              "profit_usd", "hf_before", "hf_after")  # fmt: skip
INT_KEYS = ("t", "k", "pos", "col")
IMPACT_KEYS = ("impact_usd", "unfilled_usd", "skipped_usd")


def _per_pos(events: dict[str, np.ndarray], key: str | None, n: int) -> np.ndarray:
    w = None if key is None else events[key]
    return np.bincount(events["pos"], weights=w, minlength=n)


@dataclass
class PathRun:
    hf: np.ndarray  # (T, N) health factor at each point before any liquidation (inf: no debt)
    events: dict[str, np.ndarray]  # one entry per liquidation: t, k, pos, repaid/seized/bonus/fee USD...
    final: fv.Batch
    min_events: dict[str, np.ndarray] | None = None  # same keys, minimum path
    min_final: fv.Batch | None = None
    topup_usd: np.ndarray | None = None  # (N,) self-rescue deposits (capital kept, not a cost)
    min_topup_usd: np.ndarray | None = None
    # (N,) prereg §5 (b) "hanging debt": debt USD at the last point of positions still HF < 1
    # there whose last liquidation attempt was refused because profit < pi; 0 otherwise.
    hanging_debt_usd: np.ndarray | None = None
    min_hanging_debt_usd: np.ndarray | None = None
    # (T,) calls refused per point (profit rule, incl. marginal impact) on each lane
    refused: np.ndarray | None = None
    min_refused: np.ndarray | None = None
    # (N,) debt USD at the end of positions HF < 1 whose last attempt would revert with
    # MustNotLeaveDust ("dust" group, NOT in hanging/b1; prereg "Làm rõ" 2026-11-20 (2)).
    dust_debt_usd: np.ndarray | None = None
    min_dust_debt_usd: np.ndarray | None = None
    # per collateral column, refused calls: see run_path.new_refused_stats (prereg "Làm rõ" (3))
    refused_by_asset: dict[str, np.ndarray] | None = None
    min_refused_by_asset: dict[str, np.ndarray] | None = None

    def impact_usd(self) -> np.ndarray:
        """(N,) Uniswap impact cost allocated to each position's liquidations (USD)."""
        return self.per_position("impact_usd")

    def unfilled_usd(self) -> np.ndarray:
        """(N,) part of :meth:`impact_usd` that is unfilled volume, lost entirely (USD)."""
        return self.per_position("unfilled_usd")

    def skipped_usd(self) -> np.ndarray:
        """(N,) seized value of assets without a Uniswap route (no impact counted, USD)."""
        return self.per_position("skipped_usd")

    def impact_totals(self) -> dict[str, float]:
        return {k: float(self.events[k].sum()) for k in IMPACT_KEYS}

    def per_position(self, key: str) -> np.ndarray:
        """Sum of event field ``key`` per position (length N)."""
        return _per_pos(self.events, key, self.hf.shape[1])

    def n_liquidations(self) -> np.ndarray:
        return _per_pos(self.events, None, self.hf.shape[1]).astype(int)

    def min_per_position(self, key: str) -> np.ndarray:
        assert self.min_events is not None, "run_path(..., with_minimum=True)"
        return _per_pos(self.min_events, key, self.hf.shape[1])

    def xb(self) -> np.ndarray:
        """``XB(i)``: bonus paid on the rule path minus on the minimum path, USD (may be < 0)."""
        return self.per_position("bonus_usd") - self.min_per_position("bonus_usd")

    def xc(self) -> np.ndarray:
        """``XC(i)``: collateral seized on the rule path minus on the minimum path, USD."""
        return self.per_position("seized_usd") - self.min_per_position("seized_usd")

    def liquidator_profit(self) -> np.ndarray:
        """Liquidator profit per position, ``sum_j (bonus_j - impact_j - G)`` USD (prereg §5)."""
        return self.per_position("profit_usd")

    def bad_debt(self) -> np.ndarray:
        """Prereg §5 (a): deficit burned when collateral ran out, USD per position."""
        return self.per_position("bad_debt_usd")


def _hanging(b: fv.Batch, price: np.ndarray, blocked: np.ndarray) -> np.ndarray:
    hf = fv.health_factor(b, price)
    return np.where(blocked & (hf < 1.0), fv.debt_usd(b, price).sum(axis=1), 0.0)


Step = Callable[[fv.Batch, np.ndarray], tuple[fv.Batch, np.ndarray, dict[str, np.ndarray]]]


def greedy_step(g: float) -> Step:
    """One ``liquidate_once`` call with greed ``g``."""

    def step(sub: fv.Batch, p: np.ndarray):
        after, liq = fv.liquidate_once(sub, p, g)
        fee_usd = liq.protocol_fee * p[np.arange(sub.n), liq.col]
        return after, liq.executed, {
            "col": liq.col, "sold": liq.seized,
            "debt_repaid_usd": liq.debt_repaid_usd, "seized_usd": liq.seized_usd,
            "bonus_usd": liq.bonus_usd, "protocol_fee_usd": fee_usd, "bad_debt_usd": liq.bad_debt_usd,
            "dust": liq.dust,
        }  # fmt: skip

    return step


def minimum_step(sub: fv.Batch, p: np.ndarray):
    """One minimum liquidation (target HF 1.0) applied with bad debt burned."""
    m = fm.minimum_liquidation(sub, p)
    ran = m.debt_to_cover > 0
    after, bad = fv.settle(sub, p, ran, m.col, m.dbt, m.debt_to_cover, m.seized, m.collateral_capped)
    fee_usd = m.protocol_fee * p[np.arange(sub.n), m.col]
    return after, ran, {
        "col": m.col, "sold": m.seized, "debt_repaid_usd": m.debt_repaid_usd, "seized_usd": m.seized_usd, "bonus_usd": m.bonus_usd,
        "protocol_fee_usd": fee_usd, "bad_debt_usd": bad,
    }  # fmt: skip


PROFIT_TOL = 1e-9  # a bonus of exactly 0 (factor 1.0) may come out as -1e-12 in float


def _due_now(hf: np.ndarray, due: np.ndarray, t: int, delay: int, floor: float) -> np.ndarray:
    """Rows the liquidator acts on at ``t``; updates the schedule ``due`` (-1: none) in place.

    A position first seen below ``floor`` at ``t`` is scheduled for ``t + delay`` and acted on
    then only if still below; either way the schedule is cleared at that point.
    """
    under = hf < floor
    due[under & (due < 0)] = t + delay
    act = np.flatnonzero(under & (due == t))
    due[due == t] = -1
    return act


@dataclass
class _Rescue:
    """Self-rescue schedule of one lane: ``armed`` = will rescue and has not been triggered yet."""

    armed: np.ndarray  # bool (N,)
    at: np.ndarray  # step of the top-up, -1 none
    usd: np.ndarray  # USD deposited so far

    @classmethod
    def new(cls, will: np.ndarray) -> _Rescue:
        return cls(will.copy(), np.full(will.size, -1), np.zeros(will.size))


def _rescue(b, price, t, hf, st: _Rescue, bor: Borrower, mask: _Mask | None, ref) -> np.ndarray:
    """Schedule first crossings of ``bor.trigger``, top up the rows due at ``t``; returns new HF."""
    first = st.armed & (hf < bor.trigger)
    st.at[first] = t + bor.r
    st.armed &= ~first
    rows = np.flatnonzero(st.at == t)
    if rows.size == 0:
        return hf
    st.usd[rows] += top_up(b, price, rows, bor.target)
    st.at[rows] = -1
    return _hf(b, price, mask, ref)


def _hf(b: fv.Batch, price: np.ndarray, mask: _Mask | None, ref: np.ndarray | None) -> np.ndarray:
    return fv.health_factor(b, price) if mask is None else mask.hf(b, price, ref)


class _Mask:
    """Exact HF only near the threshold (prereg §6b).

    Every ``refresh`` points HF is computed for everyone (``ref``, at point ``tau``). In between,
    with balances unchanged, ``HF_t >= HF_tau * min_a(r_t/r_tau) / max_a(r_t/r_tau)`` over all
    asset columns; positions whose bound is below ``near`` (or were near since the last
    refresh) get the exact HF, the others the bound, which is >= ``near`` > every trigger.
    """

    def __init__(self, ratios: np.ndarray, near: float, refresh: int):
        self.log_r, self.near, self.refresh = np.log(ratios), near, refresh
        self.rows = np.zeros(0, dtype=int)
        self.factor = 1.0

    def update(self, t: int, refs: Sequence[np.ndarray]) -> None:
        """Call once per point after a refresh decision; ``refs`` are the lanes' last full HF."""
        d = self.log_r[t] - self.log_r[self.tau]
        self.factor = float(np.exp(d.min() - d.max()))
        lo = np.minimum.reduce(refs) * self.factor
        self.sticky |= lo < self.near
        self.rows = np.flatnonzero(self.sticky)

    def start(self, t: int, n: int) -> None:
        self.tau, self.sticky = t, np.zeros(n, dtype=bool)

    def hf(self, b: fv.Batch, price: np.ndarray, ref: np.ndarray) -> np.ndarray:
        out = ref * self.factor
        out[self.rows] = fv.health_factor_rows(b, price, self.rows)
        return out


class _Accept:
    """Sequential acceptance of one step's calls under impact (prereg "Làm rõ" 2026-11-20).

    Candidates of a round are taken in decreasing ``bonus / seized``; a call is accepted if its
    MARGINAL step cost ``C(V + v) - C(V)`` is <= ``bonus - G - pi``, ``V`` = volume per asset
    accepted so far in the step (all rounds), ``C`` = total cost over all assets (so a sale that
    raises the shared WETH/USDC hop of other assets is charged for it). Each accepted call carries
    its marginal cost (and marginal unfilled/skipped): they telescope to ``C(V_final)``. Later
    rounds (a position's 2nd, 3rd... call) come after every 1st call of the step.
    """

    def __init__(self, liq: Liquidator, t: int, n_assets: int):
        self.liq, self.t = liq, t
        self.tok, self.usd = np.zeros(n_assets), np.zeros(n_assets)
        self.cur = np.zeros(3)  # total cost, unfilled, skipped at the accepted volume

    def decide(self, rec: dict[str, np.ndarray], ran: np.ndarray) -> np.ndarray:
        """Accepted rows of one round; fills the impact/profit fields of ``rec``."""
        liq, seized, bonus = self.liq, rec["seized_usd"], rec["bonus_usd"]
        marg, ok = np.zeros((3, ran.size)), np.zeros(ran.size, dtype=bool)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(seized > 0, bonus / seized, 0.0)
        idx = np.flatnonzero(ran)
        for i in idx[np.argsort(-ratio[idx], kind="stable")]:
            m, new = np.zeros(3), None
            if seized[i] > 0:
                c = rec["col"][i]
                tok, usd = self.tok.copy(), self.usd.copy()
                tok[c] += rec["sold"][i]
                usd[c] += seized[i]
                new = np.array([x.sum() for x in liq.impact(self.t, tok, usd)])
                m = new - self.cur
            marg[:, i] = m  # kept for refused calls too (stats); only accepted rows are logged
            if bonus[i] - m[0] - liq.gas < liq.min_profit - PROFIT_TOL:
                continue
            ok[i] = True
            if new is not None:
                self.tok, self.usd, self.cur = tok, usd, new
        rec["impact_usd"], rec["unfilled_usd"], rec["skipped_usd"] = marg
        rec["profit_usd"] = liq.profit(rec, marg[0])
        return ok


REFUSED_KEYS = ("n", "seized_usd", "bonus_usd", "impact_usd", "unfilled_usd", "skipped_usd")


def new_refused_stats(n_assets: int) -> dict[str, np.ndarray]:
    """Per collateral column: refused calls (count, seized/bonus USD, marginal impact/unfilled/skipped)."""
    return {k: np.zeros(n_assets) for k in REFUSED_KEYS}


def _add_refused(stats: dict[str, np.ndarray], rec: dict[str, np.ndarray], bad: np.ndarray) -> None:
    col = rec["col"][bad]
    np.add.at(stats["n"], col, 1.0)
    for k in REFUSED_KEYS[1:]:
        np.add.at(stats[k], col, rec[k][bad])


def _liquidate_point(b, price, t, rows, step, hf_floor, max_liq, ev, liq: Liquidator, blocked,
                     acc: _Accept | None = None, dusty: np.ndarray | None = None,
                     rstats: dict[str, np.ndarray] | None = None) -> int:  # fmt: skip
    """Liquidate ``rows`` of ``b`` in place at point ``t`` until HF >= ``hf_floor``; log into ``ev``.

    A refused call is not run and ends that position's turn at this point (it is looked at again
    at a later point if still HF < 1). Without impact (``acc`` None) a call is refused if its
    profit (:meth:`Liquidator.profit`) is below ``liq.min_profit``; with impact :class:`_Accept`
    decides. ``blocked`` (N,) / ``dusty`` (N,) say why the LAST attempt of a position did not run:
    refused for profit / would revert with ``MustNotLeaveDust`` (prereg "Làm rõ" 2026-11-20 (2));
    both are cleared when a call runs, each clears the other. ``rstats`` (see
    :func:`new_refused_stats`) accumulates refused calls per collateral asset (with impact: their
    marginal cost at refusal). Returns the number of refused calls.
    """
    refused = 0
    for k in range(1, max_liq + 1):
        if rows.size == 0:
            return refused
        sub, p_sub = b.take(rows), price[rows]
        hf_before = fv.health_factor(sub, p_sub)
        after, ran, rec = step(sub, p_sub)
        dust = rec.pop("dust", np.zeros(sub.n, dtype=bool)) & ~ran
        if acc is None:
            zero = np.zeros(sub.n)
            rec["impact_usd"], rec["unfilled_usd"], rec["skipped_usd"] = zero, zero, zero
            rec["profit_usd"] = liq.profit(rec)
            ok = ran & (rec["profit_usd"] >= liq.min_profit - PROFIT_TOL)
        else:
            ok = acc.decide(rec, ran)
        bad = ran & ~ok
        refused += int(bad.sum())
        if rstats is not None and bad.any():
            _add_refused(rstats, rec, bad)
        blocked[rows[bad]] = True
        blocked[rows[ok | dust]] = False
        if dusty is not None:
            dusty[rows[dust]] = True
            dusty[rows[ok | bad]] = False
        if (ok != ran).any():
            after, ran = keep_rows(sub, after, ok), ok
        if not ran.any():
            return refused
        hf_after = fv.health_factor(after, p_sub)
        cnt = int(ran.sum())
        ev["t"].append(np.full(cnt, t))
        ev["k"].append(np.full(cnt, k))
        ev["pos"].append(rows[ran])
        ev["hf_before"].append(hf_before[ran])
        ev["hf_after"].append(hf_after[ran])
        for key, val in rec.items():
            ev[key].append(val[ran])
        b.put(rows, after)
        rows = rows[ran & (hf_after < hf_floor)]
    return refused


def _point(b, price, t, rows, step, hf_floor, max_liq, ev, liq: Liquidator, blocked, dusty, rstats) -> int:
    """One lane at point ``t`` (impact, if any, nothing fed back into oracle prices); # refused."""
    acc = None if liq.impact is None else _Accept(liq, t, b.coll.shape[1])
    return _liquidate_point(b, price, t, rows, step, hf_floor, max_liq, ev, liq, blocked, acc, dusty, rstats)


def _events(ev: dict[str, list[np.ndarray]]) -> dict[str, np.ndarray]:
    return {
        k: (np.concatenate(v) if v else np.zeros(0)).astype(int if k in INT_KEYS else float)
        for k, v in ev.items()
    }


def run_path(
    batch: fv.Batch,
    price0: np.ndarray,
    ratios: np.ndarray,
    *,
    g: float = 1.0,
    max_liq_per_point: int = MAX_LIQ_PER_POINT,
    with_minimum: bool = True,
    liquidator: Liquidator | None = None,
    borrower: Borrower | None = None,
    rng: np.random.Generator | None = None,
    near_hf: float | None = None,
    refresh: int = 12,
) -> PathRun:
    """Liquidate along the path; ``price0`` is ``(N, A)`` USD at t0, ``ratios`` from :func:`path_ratios`.

    ``liquidator`` (default ``Liquidator(g=g)``) sets greed, delay and profit rule; the minimum
    path uses the same delay and profit rule on its own state. ``borrower`` (default: no
    self-rescue) draws who rescues once from ``rng`` (required if ``borrower.p > 0``); the
    minimum path uses the same draw. At each point the top-up comes before any liquidation.

    ``near_hf`` (e.g. 1.10; must exceed every trigger) turns on :class:`_Mask`: events are
    unchanged, but ``hf`` then holds a lower bound (>= ``near_hf``) for positions far from it.
    """
    liq = liquidator or Liquidator(g=g)
    bor = borrower or Borrower()
    b = batch.copy()
    bm = batch.copy() if with_minimum else None
    n_t = ratios.shape[0]
    hf_series = np.empty((n_t, b.n))
    ev: dict[str, list[np.ndarray]] = {k: [] for k in EVENT_KEYS}
    evm: dict[str, list[np.ndarray]] = {k: [] for k in EVENT_KEYS}
    due, due_m = np.full(b.n, -1), np.full(b.n, -1)
    blocked, blocked_m = np.zeros(b.n, dtype=bool), np.zeros(b.n, dtype=bool)
    dusty, dusty_m = np.zeros(b.n, dtype=bool), np.zeros(b.n, dtype=bool)
    n_a = b.coll.shape[1]
    rstats, rstats_m = new_refused_stats(n_a), new_refused_stats(n_a)
    will = np.zeros(b.n, dtype=bool) if bor.p <= 0 else rng.random(b.n) < bor.p
    res, res_m = _Rescue.new(will), _Rescue.new(will)
    step = greedy_step(liq.g)
    floor_m = 1.0 - MIN_HF_EPS
    mask = None if near_hf is None else _Mask(ratios, near_hf, refresh)
    ref = ref_m = None
    refused, refused_m = np.zeros(n_t, dtype=int), np.zeros(n_t, dtype=int)
    for t in range(n_t):
        price = price0 * ratios[t]
        if mask is not None:
            if t % refresh == 0:
                mask.start(t, b.n)
                ref = fv.health_factor(b, price)
                ref_m = fv.health_factor(bm, price) if bm is not None else ref
            mask.update(t, (ref, ref_m))
        hf = _hf(b, price, mask, ref)
        if will.any():
            hf = _rescue(b, price, t, hf, res, bor, mask, ref)
        hf_series[t] = hf
        rows = _due_now(hf, due, t, liq.delay, 1.0)
        refused[t] = _point(b, price, t, rows, step, 1.0, max_liq_per_point, ev, liq, blocked, dusty, rstats)
        if bm is not None:
            hf_m = _hf(bm, price, mask, ref_m)
            if will.any():
                hf_m = _rescue(bm, price, t, hf_m, res_m, bor, mask, ref_m)
            rows_m = _due_now(hf_m, due_m, t, liq.delay, floor_m)
            refused_m[t] = _point(
                bm, price, t, rows_m, minimum_step, floor_m, max_liq_per_point, evm, liq, blocked_m,
                dusty_m, rstats_m,
            )  # fmt: skip
    p_end = price0 * ratios[-1]
    return PathRun(
        hf=hf_series,
        events=_events(ev),
        final=b,
        min_events=_events(evm) if bm is not None else None,
        min_final=bm,
        topup_usd=res.usd,
        min_topup_usd=res_m.usd if bm is not None else None,
        hanging_debt_usd=_hanging(b, p_end, blocked),
        min_hanging_debt_usd=_hanging(bm, p_end, blocked_m) if bm is not None else None,
        refused=refused,
        min_refused=refused_m if bm is not None else None,
        dust_debt_usd=_hanging(b, p_end, dusty),
        min_dust_debt_usd=_hanging(bm, p_end, dusty_m) if bm is not None else None,
        refused_by_asset=rstats,
        min_refused_by_asset=rstats_m if bm is not None else None,
    )


# ============================================================================ v2 (prereg-montecarlo-v2)
class _WindowAccept(_Accept):
    """:class:`_Accept` với V khởi đầu = lượng bán trong cửa sổ phục hồi (v2 §2, §3d).

    ``t`` = chỉ số thời điểm đánh giá (trạng thái pool của hook impact), ``block`` = block của nó. Chi phí
    biên của một lệnh = ``C(V + v) − C(V)`` tại trạng thái pool của ``t``; :meth:`commit` ghi lượng bán
    mới của thời điểm này vào ``window``."""

    def __init__(self, liq: Liquidator, t: int, n_assets: int, window: sz.Window, block: int):
        super().__init__(liq, t, n_assets)
        self.window, self.block = window, block
        self.tok, self.usd = window.volume(block)
        self.tok0, self.usd0 = self.tok.copy(), self.usd.copy()
        if self.usd.any():
            self.cur = self._total(self.tok, self.usd)

    def _total(self, tok: np.ndarray, usd: np.ndarray) -> np.ndarray:
        return np.array([x.sum() for x in self.liq.impact(self.t, tok, usd)])

    def trial(self, c: int, sold: float, usd: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(chi phí biên [cost, unfilled, skipped], tổng mới, tok mới, usd mới) nếu bán thêm ``sold`` của cột ``c``."""
        if usd <= 0:
            return np.zeros(3), self.cur, self.tok, self.usd
        tok, us = self.tok.copy(), self.usd.copy()
        tok[c] += sold
        us[c] += usd
        new = self._total(tok, us)
        return new - self.cur, new, tok, us

    def commit(self) -> None:
        self.window.add(self.block, self.tok - self.tok0, self.usd - self.usd0)


def _sized_round(sub: fv.Batch, p: np.ndarray, liq: Liquidator, acc: _WindowAccept | None,
                 sizing: bool = True, dust_shrink: bool = True):  # fmt: skip
    """Một vòng lệnh (mỗi vị thế ≤ 1 lệnh) với cỡ tự thu nhỏ §2; thứ tự nhận như :class:`_Accept`.

    Trả ``(after, ran, rec, dust, bad)``: ``bad`` = từ chối vì lãi; ``dust`` = từ chối vì bụi. ``rec`` của dòng
    bị từ chối mang số đo của lệnh cỡ X (cho thống kê). ``sizing=False``: chỉ thử X (như v1);
    ``dust_shrink=False``: X/x* để lại bụi → từ chối luôn (như v1)."""
    pr = sz.prepare(sub, p, liq.g)
    n = sub.n
    seized, repaid, fee, xs = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    capped = np.zeros(n, dtype=bool)
    marg, ran, dust, bad = np.zeros((3, n)), np.zeros(n, dtype=bool), np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    s_usd, b_usd = np.zeros(n), np.zeros(n)
    cand = [i for i in np.flatnonzero(pr.x_max > 0) if sz.amounts(pr, i, pr.x_max[i])[1] > 0]
    ratio = {i: 1.0 - 1.0 / pr.bonus[i] for i in cand}
    for i in sorted(cand, key=lambda i: -ratio[i]):
        pc, pd, c = pr.pc[i], pr.pd[i], int(pr.col[i])
        memo: dict[float, tuple] = {}

        def evaluate(x: float, i=i, pc=pc, pd=pd, c=c, memo=memo):
            if x not in memo:
                s, r, f, cap = sz.amounts(pr, i, x)
                tr = (np.zeros(3), None, None, None) if acc is None else acc.trial(c, s, s * pc)
                memo[x] = (s, r, f, cap, s * pc - r * pd, tr)
            return memo[x]

        def ok(x: float) -> bool:
            e = evaluate(x)
            return e[4] - e[5][0][0] - liq.gas >= liq.min_profit - PROFIT_TOL

        x_max = float(pr.x_max[i])
        x = sz.find_size(ok, x_max) if sizing else (x_max if ok(x_max) else None)
        if x is not None and sz.leaves_dust(pr, i, x):
            x2 = sz.dust_cap(pr, i, x) if dust_shrink else 0.0
            x = x2 if x2 > 0 and ok(x2) else None
            dust[i] = x is None
        e = evaluate(x_max if x is None else x)
        s_usd[i], b_usd[i], marg[:, i] = e[0] * pc, e[4], e[5][0]
        if x is None:
            bad[i] = not dust[i]
            continue
        ran[i], xs[i] = True, x / x_max
        seized[i], repaid[i], fee[i], capped[i] = e[0], e[1], e[2], e[3]
        if acc is not None and e[5][1] is not None:
            acc.cur, acc.tok, acc.usd = e[5][1], e[5][2], e[5][3]
    after, bad_debt = fv.settle(sub, p, ran, pr.col, pr.dbt, repaid, seized, capped)
    rows = np.arange(n)
    rec = {
        "col": pr.col, "sold": seized, "debt_repaid_usd": repaid * pr.pd, "seized_usd": np.where(ran, seized * pr.pc, s_usd),
        "bonus_usd": b_usd, "protocol_fee_usd": fee * p[rows, pr.col], "bad_debt_usd": bad_debt,
        "impact_usd": marg[0], "unfilled_usd": marg[1], "skipped_usd": marg[2],
        "profit_usd": b_usd - marg[0] - liq.gas, "x_frac": xs,
    }  # fmt: skip
    return after, ran, rec, dust, bad


EVENT_KEYS_V2 = (*EVENT_KEYS, "x_frac")


def _point_v2(b, price, t, block, rows, hf_floor, max_liq, ev, liq: Liquidator, blocked, dusty, rstats,
              win: sz.Window, minimum: bool, sizing: bool, dust_shrink: bool) -> int:  # fmt: skip
    """Một làn tại thời điểm ``t`` (block ``block``): như :func:`_liquidate_point` nhưng lệnh luật tự thu
    nhỏ (§2) và chi phí impact tính trên cửa sổ phục hồi ``win`` (§3d). Đường tối thiểu: lượng
    ``minimum_liquidation`` giữ nguyên, nhận/từ chối theo :class:`_WindowAccept`. Trả số lệnh từ chối."""
    # hook impact nhận BLOCK (trạng thái pool theo block, §3d); events["t"] vẫn là chỉ số thời điểm
    acc = None if liq.impact is None else _WindowAccept(liq, block, b.coll.shape[1], win, block)
    refused = 0
    for k in range(1, max_liq + 1):
        if rows.size == 0:
            break
        sub, p_sub = b.take(rows), price[rows]
        hf_before = fv.health_factor(sub, p_sub)
        if minimum:
            after, ran0, rec = minimum_step(sub, p_sub)
            if acc is None:
                zero = np.zeros(sub.n)
                rec["impact_usd"], rec["unfilled_usd"], rec["skipped_usd"] = zero, zero, zero
                rec["profit_usd"] = liq.profit(rec)
                ran = ran0 & (rec["profit_usd"] >= liq.min_profit - PROFIT_TOL)
            else:
                ran = acc.decide(rec, ran0)
            bad, dust = ran0 & ~ran, np.zeros(sub.n, dtype=bool)
            rec["x_frac"] = np.ones(sub.n)
            if (ran != ran0).any():
                after = keep_rows(sub, after, ran)
        else:
            after, ran, rec, dust, bad = _sized_round(sub, p_sub, liq, acc, sizing, dust_shrink)
        refused += int(bad.sum())
        if rstats is not None and bad.any():
            _add_refused(rstats, rec, bad)
        blocked[rows[bad]] = True
        blocked[rows[ran | dust]] = False
        dusty[rows[dust]] = True
        dusty[rows[ran | bad]] = False
        if not ran.any():
            break
        hf_after = fv.health_factor(after, p_sub)
        cnt = int(ran.sum())
        ev["t"].append(np.full(cnt, t))
        ev["k"].append(np.full(cnt, k))
        ev["pos"].append(rows[ran])
        ev["hf_before"].append(hf_before[ran])
        ev["hf_after"].append(hf_after[ran])
        for key, val in rec.items():
            ev[key].append(val[ran])
        b.put(rows, after)
        rows = rows[ran & (hf_after < hf_floor)]
    if acc is not None:
        acc.commit()
    return refused


@dataclass
class PathRunV2(PathRun):
    blocks: np.ndarray | None = None  # (T,) block của mỗi thời điểm đánh giá (events["t"] trỏ vào đây)
    is_event: np.ndarray | None = None  # (T,) bool: thời điểm thuộc E (giá đổi)


class _Lane:
    """Trạng thái một làn (luật hoặc tối thiểu) theo thời gian block."""

    def __init__(self, b: fv.Batch, minimum: bool, will: np.ndarray, window: int):
        n, n_a = b.n, b.coll.shape[1]
        self.b, self.minimum = b, minimum
        self.floor = 1.0 - MIN_HF_EPS if minimum else 1.0
        self.ev: dict[str, list[np.ndarray]] = {k: [] for k in EVENT_KEYS_V2}
        self.due = np.full(n, -1)
        self.blocked, self.dusty = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
        self.rstats = new_refused_stats(n_a)
        self.will, self.res = will, _Rescue.new(will)
        self.win = sz.Window(n_a, window)
        self.pending: set[int] = set()  # block mà làn phải xét dù không có sự kiện (trễ k, tự cứu r)
        self.refused: list[int] = []

    def step(self, price, ti, block, is_event, liq: Liquidator, bor: Borrower, max_liq, sizing, dust_shrink,
             push: Callable[[int], None]) -> np.ndarray:  # fmt: skip
        """HF tại block (sau tự cứu, trước thanh lý); chỉ hành động nếu block ∈ E hoặc làn có lịch ở block."""
        k = liq.delay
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
            hf = _rescue(self.b, price, block, hf, self.res, bor, None, None)
            for a in np.unique(self.res.at[self.res.at > block]):
                later(int(a))
        under = hf < self.floor
        self.due[under & (self.due < 0)] = block + k
        rows = np.flatnonzero(under & (self.due == block))
        self.due[self.due == block] = -1
        if k > 0 and under.any():
            later(block + k)
        n_ref = _point_v2(self.b, price, ti, block, rows, self.floor, max_liq, self.ev, liq, self.blocked,
                          self.dusty, self.rstats, self.win, self.minimum, sizing, dust_shrink)  # fmt: skip
        if k > 0 and rows.size:  # k đếm lại từ đầu nếu HF còn < 1 sau thanh lý (Làm rõ v1)
            again = rows[fv.health_factor_rows(self.b, price, rows) < self.floor]
            if again.size:
                self.due[again] = block + k
                later(block + k)
        self.refused.append(n_ref)
        return hf


def run_path_v2(
    batch: fv.Batch,
    price0: np.ndarray,
    blocks: np.ndarray,
    ratios: np.ndarray,
    *,
    liquidator: Liquidator | None = None,
    borrower: Borrower | None = None,
    rng: np.random.Generator | None = None,
    with_minimum: bool = True,
    max_liq_per_point: int = MAX_LIQ_PER_POINT,
    sizing: bool = True,
    dust_shrink: bool = True,
    window: int = 25,
    end_block: int | None = None,
) -> PathRunV2:
    """Đường v2 theo thời gian sự kiện (prereg v2 §2–§3).

    ``blocks`` (M,) = dãy block sự kiện E tăng dần (phần tử đầu = block snapshot), ``ratios`` (M, A) = giá cuối
    block e / giá snapshot. Giá tại block b = giá sự kiện cuối ≤ b. Thời điểm đánh giá = E ∪ (E + k) (≤
    ``end_block``, mặc định E cuối) cộng các block lịch đếm lại k / tự cứu r. ``liquidator.delay`` = k và
    ``borrower.r`` = r tính bằng BLOCK. Hook ``liquidator.impact(block, tok, usd)`` nhận block.
    """
    import heapq

    liq = liquidator or Liquidator()
    bor = borrower or Borrower()
    E = np.asarray(blocks, dtype=np.int64)
    end = int(E[-1]) if end_block is None else int(end_block)
    n = batch.n
    will = np.zeros(n, dtype=bool) if bor.p <= 0 else rng.random(n) < bor.p
    lanes = [_Lane(batch.copy(), False, will, window)]
    if with_minimum:
        lanes.append(_Lane(batch.copy(), True, will, window))
    e_set = set(E.tolist())
    heap = sorted(e_set | {int(e) + liq.delay for e in E})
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
        hf_series.append(lanes[0].step(price, ti, blk, ev_now, liq, bor, max_liq_per_point, sizing, dust_shrink, push))
        for ln in lanes[1:]:
            ln.step(price, ti, blk, ev_now, liq, bor, max_liq_per_point, sizing, dust_shrink, push)
    r, m = lanes[0], (lanes[1] if with_minimum else None)
    t_arr = np.array(times, dtype=np.int64)
    return PathRunV2(
        hf=np.array(hf_series),
        events=_events(r.ev),
        final=r.b,
        min_events=_events(m.ev) if m else None,
        min_final=m.b if m else None,
        topup_usd=r.res.usd,
        min_topup_usd=m.res.usd if m else None,
        hanging_debt_usd=_hanging(r.b, price, r.blocked),
        min_hanging_debt_usd=_hanging(m.b, price, m.blocked) if m else None,
        refused=np.array(r.refused, dtype=int),
        min_refused=np.array(m.refused, dtype=int) if m else None,
        dust_debt_usd=_hanging(r.b, price, r.dusty),
        min_dust_debt_usd=_hanging(m.b, price, m.dusty) if m else None,
        refused_by_asset=r.rstats,
        min_refused_by_asset=m.rstats if m else None,
        blocks=t_arr,
        is_event=np.isin(t_arr, E),
    )
