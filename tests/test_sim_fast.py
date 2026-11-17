"""Fast float engine (``liqex.sim.fast_v3``) vs the wei-exact ``v3_rules`` (prereg §6b).

The repo stores no reserve configuration offline (``ingest.v3_position`` reads it over RPC), so
the parameters below are close to Ethereum Core settings (as in ``tests/fixtures.py``), not read
from chain. Positions are random but valid, with a fixed seed.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.math import RAY
from liqex.engine.stress import _v3_pair
from liqex.engine.types import EModeCategory, PositionState, ReserveState
from liqex.sim import fast_v3 as fv

# symbol, decimals, price USD, ltv, threshold, bonus, protocol fee (bps)
ASSETS = [
    ("WETH", 18, 4_000.0, 8_050, 8_300, 10_500, 1_000),
    ("WBTC", 8, 110_000.0, 7_300, 7_800, 10_500, 1_000),
    ("USDC", 6, 1.0, 7_500, 7_800, 10_450, 1_000),
    ("USDT", 6, 1.0, 7_500, 7_800, 10_450, 1_000),
    ("wstETH", 18, 4_800.0, 7_850, 8_100, 10_600, 1_000),
    ("LINK", 18, 20.0, 6_600, 7_100, 10_700, 2_000),
]
ADDR = [f"0x{j + 1:040x}" for j in range(len(ASSETS))]
# ETH-correlated eMode: WETH (id 0) and wstETH (id 4) as collateral.
ETH_EMODE = EModeCategory(1, ltv=9_300, liquidation_threshold=9_500, liquidation_bonus=10_100,
                          collateral_bitmap=0b10001)  # fmt: skip
SEED = 20261117
REL = 1e-6


def _reserve(j: int, rng: np.random.Generator) -> ReserveState:
    sym, dec, px, ltv, lt, bonus, fee = ASSETS[j]
    return ReserveState(
        asset=ADDR[j], symbol=sym, decimals=dec, reserve_id=j,
        price=int(px * rng.uniform(0.7, 1.3) * 1e8),
        ltv=ltv, liquidation_threshold=lt, liquidation_bonus=bonus, liquidation_protocol_fee=fee,
        normalized_income=int(RAY * rng.uniform(1.0, 1.2)),
        normalized_debt=int(RAY * rng.uniform(1.0, 1.4)),
    )  # fmt: skip


def _scaled(usd: float, r: ReserveState, index: int) -> int:
    return int(usd / (r.price / 1e8) * r.asset_unit * RAY // index)


def random_position(
    rng: np.random.Generator, hf_range: tuple[float, float] = (0.5, 1.3)
) -> PositionState:
    """1-3 collaterals, 1-2 debts, HF roughly in ``hf_range``, sizes $300 - $3M."""
    n = len(ASSETS)
    cols = set(rng.choice(n, size=rng.integers(1, 4), replace=False).tolist())
    debts = set(rng.choice(n, size=rng.integers(1, 3), replace=False).tolist())
    emode = ETH_EMODE if cols <= {0, 4} and rng.random() < 0.5 else EModeCategory(0)
    reserves = {j: _reserve(j, rng) for j in cols | debts}
    weighted = 0.0
    for j in cols:
        r = reserves[j]
        usd = float(np.exp(rng.uniform(np.log(300), np.log(3e6))))
        scaled = _scaled(usd, r, r.normalized_income)
        reserves[j] = r = replace(r, scaled_a_token_balance=scaled, used_as_collateral=True)
        lt = emode.liquidation_threshold if emode.allows_collateral(j) else r.liquidation_threshold
        weighted += usd * lt / 1e4
    total_debt = weighted / rng.uniform(*hf_range)
    shares = rng.dirichlet(np.ones(len(debts)))
    for share, j in zip(shares, sorted(debts), strict=True):
        r = reserves[j]
        scaled = max(_scaled(total_debt * share, r, r.normalized_debt), 1)
        reserves[j] = replace(r, scaled_variable_debt=scaled, is_borrowed=True)
    return PositionState(user="0x" + "11" * 20, block=1, market="v3-core",
                         reserves=tuple(reserves[j] for j in sorted(reserves)), emode=emode)  # fmt: skip


@pytest.fixture(scope="module")
def positions() -> list[PositionState]:
    rng = np.random.default_rng(SEED)
    return [random_position(rng) for _ in range(400)]


def _hf_wei(p: PositionState) -> float:
    hf = v3.calculate_account_data(p).health_factor
    return np.inf if hf == v3.MAX_UINT256 else hf / 1e18


def test_health_factor_matches_wei_engine(positions):
    batch, price = fv.from_positions(positions, ADDR)
    fast = fv.health_factor(batch, price)
    wei = np.array([_hf_wei(p) for p in positions])
    rel = np.abs(fast - wei) / wei
    assert rel.max() <= REL, rel.max()
    assert (wei < 1).sum() > 100 and (wei >= 1).sum() > 50  # both regimes covered


def _wei_once(p: PositionState, g: float) -> dict | None:
    """Wei engine, ``stress._v3_step`` pair rule; ``None`` where the call would not run."""
    acct = v3.calculate_account_data(p)
    pair = _v3_pair(p)
    if not v3.is_liquidatable(acct) or pair is None:
        return None
    c, d = p.reserve(pair[0]), p.reserve(pair[1])
    ask = v3.MAX_UINT256
    if g != 1.0:
        ask = int(g * v3.max_liquidatable_debt(p, c, d, acct)[0])
    out = v3.simulate_liquidation(p, pair[0], pair[1], ask, acct)
    if out.forced_full_by_dust or out.debt_to_liquidate == 0:
        return None
    after = v3.apply_liquidation(p, out)
    return {
        "col": ADDR.index(c.asset), "dbt": ADDR.index(d.asset),
        "repaid": out.debt_to_liquidate / d.asset_unit,
        "seized": out.collateral_seized / c.asset_unit,
        "fee": out.protocol_fee / c.asset_unit,
        "capped": out.close_factor_capped,
        "bad_debt": v3.written_off_debt_base(p, out) / 1e8,
        "hf_after": _hf_wei(after),
    }  # fmt: skip


def _rel(a: np.ndarray, b: np.ndarray, floor: float = 1e-12) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    both_inf = np.isinf(a) & np.isinf(b)
    a, b = np.where(both_inf, 1.0, a), np.where(both_inf, 1.0, b)
    return float((np.abs(a - b) / np.maximum(np.abs(b), floor)).max())


@pytest.mark.parametrize("g", [1.0, 0.3])
def test_liquidate_once_matches_wei_engine(positions, g):
    batch, price = fv.from_positions(positions, ADDR)
    after, liq = fv.liquidate_once(batch, price, g)
    wei = [_wei_once(p, g) for p in positions]
    ran = np.array([w is not None for w in wei])
    assert (liq.executed == ran).all()
    assert ran.sum() > 100
    idx = np.flatnonzero(ran)
    w = {k: np.array([wei[i][k] for i in idx]) for k in wei[idx[0]]}
    assert (liq.col[idx] == w["col"]).all() and (liq.dbt[idx] == w["dbt"]).all()
    assert (liq.close_factor_capped[idx] == w["capped"]).all()
    # The wei engine rounds every amount to the asset's smallest unit (1 satoshi for WBTC);
    # float cannot reproduce that, so allow REL plus 2 units.
    unit_c = 10.0 ** np.array([ASSETS[j][1] for j in w["col"]])
    unit_d = 10.0 ** np.array([ASSETS[j][1] for j in w["dbt"]])
    for key, fast, unit in [
        ("repaid", liq.debt_repaid, unit_d),
        ("seized", liq.seized, unit_c),
        ("fee", liq.protocol_fee, unit_c),
    ]:
        excess = np.abs(fast[idx] - w[key]) - (REL * np.abs(w[key]) + 2 / unit)
        assert excess.max() <= 0, (key, excess.max())
    # Strict 1e-6 wherever every amount is >= 1e6 smallest units (rounding <= 1e-6 by size).
    big = (np.minimum(np.minimum(w["repaid"] * unit_d, w["seized"] * unit_c), w["fee"] * unit_c)
           >= 1e6)  # fmt: skip
    assert big.sum() > 50
    hf_after = fv.health_factor(after, price)[idx]
    for key, fast in [("repaid", liq.debt_repaid[idx]), ("seized", liq.seized[idx]),
                      ("fee", liq.protocol_fee[idx]), ("hf_after", hf_after)]:  # fmt: skip
        assert _rel(fast[big], w[key][big]) <= REL, key
    # Over all rows HF after stays within 1e-5 (worst seen: 1.1e-6, a 0.009 WBTC debt).
    assert _rel(hf_after, w["hf_after"]) <= 1e-5
    # Deficit: same positions, same USD within a cent.
    assert ((liq.bad_debt_usd[idx] > 0) == (w["bad_debt"] > 0)).all()
    assert np.abs(liq.bad_debt_usd[idx] - w["bad_debt"]).max() < 0.01
    # Positions that did not run are untouched.
    assert (after.coll[~ran] == batch.coll[~ran]).all()
    assert (after.debt[~ran] == batch.debt[~ran]).all()
