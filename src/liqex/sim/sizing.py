"""Cỡ lệnh tự thu nhỏ (prereg v2 §2).

Liquidator chọn ``x* = max{x <= X : π(x) >= π}``, ``X = g × max_liquidatable_debt``. Thuật toán CỐ ĐỊNH:
(i) thử ``X``; (ii) lưới thô ``X·j/16``, j = 15…1, lấy j lớn nhất đạt (không có → từ chối); (iii) chia đôi
24 vòng trên ``[x_j, x_{j+1}]``. Quy tắc bụi (``MustNotLeaveDust``): nếu ``x*`` để lại nợ/thế chấp dưới ngưỡng
thì giảm x tới mức lớn nhất còn hợp lệ (để lại đúng ngưỡng); mức đó không đạt π → từ chối, nhóm "dust".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from liqex.sim import fast_v3 as fv

N_GRID = 16
N_BISECT = 24
PROFIT_TOL = 1e-9  # = run_path.PROFIT_TOL


def find_size(ok: Callable[[float], bool], x_max: float,
              n_grid: int = N_GRID, n_bisect: int = N_BISECT) -> float | None:
    """``x*`` theo §2 (i)–(iii); ``ok(x)`` = ``π(x) >= π``. None = từ chối (không x nào đạt)."""
    if x_max <= 0:
        return None
    if ok(x_max):
        return x_max
    j = next((j for j in range(n_grid - 1, 0, -1) if ok(x_max * j / n_grid)), None)
    if j is None:
        return None
    lo, hi = x_max * j / n_grid, x_max * (j + 1) / n_grid
    for _ in range(n_bisect):
        mid = (lo + hi) / 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return lo


@dataclass
class Prepared:
    """Cặp tài sản và các đại lượng của một lần ``liquidationCall`` cho mỗi dòng (như ``fv.liquidate_once``)."""

    hf: np.ndarray
    col: np.ndarray
    dbt: np.ndarray
    pc: np.ndarray
    pd: np.ndarray
    bal_c: np.ndarray
    bal_d: np.ndarray
    bonus: np.ndarray
    fee: np.ndarray
    x_max: np.ndarray  # X = g × max_liquidatable_debt (đơn vị tài sản nợ); 0 nếu không thanh lý được
    capped: np.ndarray  # close factor 50% áp dụng


def prepare(b: fv.Batch, price: np.ndarray, g: float = 1.0) -> Prepared:
    rows = np.arange(b.n)
    hf = fv.health_factor(b, price)
    c, d, has_pair = fv.pick_pair(b, price)
    pc, pd = price[rows, c], price[rows, d]
    bal_c, bal_d = b.coll[rows, c], b.debt[rows, d]
    coll_c_usd = np.where(b.coll_on[rows, c], bal_c * pc, 0.0)
    debt_d_usd = bal_d * pd
    total_debt = fv.debt_usd(b, price).sum(axis=1)
    cf_zone = ((coll_c_usd >= fv.MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD)
               & (debt_d_usd >= fv.MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD)
               & (hf > fv.CLOSE_FACTOR_HF_THRESHOLD))  # fmt: skip
    default_usd = fv.CLOSE_FACTOR * total_debt
    capped = cf_zone & (debt_d_usd > default_usd)
    with np.errstate(divide="ignore", invalid="ignore"):
        max_debt = np.where(capped, default_usd / pd, bal_d)
    x_max = np.where((hf < 1.0) & has_pair, np.minimum(g * max_debt, max_debt), 0.0)
    return Prepared(hf, c, d, pc, pd, bal_c, bal_d, b.bonus[rows, c], b.fee[c], np.nan_to_num(x_max), capped)


def amounts(pr: Prepared, i: int, x: float) -> tuple[float, float, float, bool]:
    """Lệnh cỡ ``x`` của dòng ``i``: (seized gồm phí, nợ trả, phí giao thức, chạm trần thế chấp)."""
    s, r, f, cap = fv.split_collateral(x, pr.pc[i], pr.pd[i], pr.bal_c[i], pr.bonus[i], pr.fee[i])
    return float(s), float(r), float(f), bool(cap)


def leaves_dust(pr: Prepared, i: int, x: float) -> bool:
    """``leaves_forbidden_dust`` (v3_rules :226) cho lệnh cỡ ``x``."""
    s, r, _, _ = amounts(pr, i, x)
    partial = (r < pr.bal_d[i]) and (s < pr.bal_c[i])
    return partial and ((pr.bal_d[i] - r) * pr.pd[i] < fv.MIN_LEFTOVER_BASE
                        or (pr.bal_c[i] - s) * pr.pc[i] < fv.MIN_LEFTOVER_BASE)  # fmt: skip


class Window:
    """Lượng đã bán mỗi tài sản trong ``width`` block gần nhất, trượt (prereg v2 §3d).

    Ở block b, V = tổng các lần bán ở block b' với ``b − width < b' <= b`` (gồm block b hiện tại)."""

    def __init__(self, n_assets: int, width: int = 25):
        self.n_assets, self.width = n_assets, width
        self.hist: list[tuple[int, np.ndarray, np.ndarray]] = []  # (block, token, USD) theo block tăng

    def volume(self, block: int) -> tuple[np.ndarray, np.ndarray]:
        self.hist = [h for h in self.hist if h[0] > block - self.width]
        tok, usd = np.zeros(self.n_assets), np.zeros(self.n_assets)
        for _, t, u in self.hist:
            tok += t
            usd += u
        return tok, usd

    def add(self, block: int, tok: np.ndarray, usd: np.ndarray) -> None:
        if not usd.any():
            return
        if self.hist and self.hist[-1][0] == block:
            self.hist[-1][1][:] += tok
            self.hist[-1][2][:] += usd
        else:
            self.hist.append((block, tok.copy(), usd.copy()))


def dust_cap(pr: Prepared, i: int, x: float) -> float:
    """x lớn nhất <= ``x`` không để lại bụi (để lại đúng ngưỡng); <= 0 nếu không có."""
    if not leaves_dust(pr, i, x):
        return x
    keep_d = pr.bal_d[i] - fv.MIN_LEFTOVER_BASE / pr.pd[i]
    keep_c = (pr.bal_c[i] - fv.MIN_LEFTOVER_BASE / pr.pc[i]) * pr.pc[i] / (pr.pd[i] * pr.bonus[i])
    return float(min(x, keep_d, keep_c))
