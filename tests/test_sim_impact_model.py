"""Uniswap impact of one step's sales (``sim.impact_model``) on the stored Oct 2025 pool data, offline."""

from __future__ import annotations

import numpy as np
import pytest

from liqex.sim import impact_model as im

LINK = "0x514910771af9ca656af840dff83e8264ecf986ca"
CBBTC = "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf"
OTHER = "0x0000000000000000000000000000000000000001"
T = 100


@pytest.fixture(scope="module")
def model():
    if not (im.DATA / "sim_uni_ticks_oct2025.npz").exists():
        pytest.skip("Uniswap data for oct2025 missing")
    return im.UniImpact("oct2025", no_route=im.NO_ROUTE_PREREG_S4)  # original §4: cbBTC routed


def test_research_default_skips_cbbtc(model):
    research = im.UniImpact("oct2025")
    assert im.CBBTC == CBBTC and CBBTC not in research.routes
    assert set(model.routes) - set(research.routes) == {CBBTC}
    r = research.impact(T, {CBBTC: (0.01, 1000.0), im.WETH: (1.0, 4000.0)})
    assert r.cost[CBBTC] == 0.0 and r.unfilled[CBBTC] == 0.0 and r.skipped[CBBTC] == 1000.0
    # Other assets unchanged by the cbBTC choice (cbBTC/USDC does not share the WETH/USDC hop).
    assert r.cost[im.WETH] == pytest.approx(model.impact(T, {im.WETH: (1.0, 4000.0)}).cost[im.WETH], rel=1e-12)


def _rate(model, asset, tokens, lam=1.0, t=T, extra=None):
    sells = {asset: (tokens, 1000.0), **(extra or {})}
    r = model.impact(t, sells, lam)
    return r.cost[asset] / 1000.0, r


def test_routes(model):
    assert model.routes[im.WETH].pair == "WETH/USDC"
    assert model.routes[CBBTC].pair == "cbBTC/USDC"
    assert model.routes[LINK].pair == "LINK/WETH"
    assert "0xdac17f958d2ee523a2206206994597c13d831ec7" not in model.routes  # USDT: no route


def test_deep_pool_costs_the_fee(model):
    # λ huge: no price move, only the fee of each hop.
    assert _rate(model, im.WETH, 1.0, lam=1e9)[0] == pytest.approx(0.003, rel=1e-6)
    assert _rate(model, CBBTC, 0.01, lam=1e9)[0] == pytest.approx(0.0005, rel=1e-6)
    assert _rate(model, LINK, 10.0, lam=1e9)[0] == pytest.approx(1 - 0.997**2, rel=1e-6)


def test_more_size_or_less_depth_costs_more(model):
    small, mid, big = (_rate(model, im.WETH, x)[0] for x in (1.0, 500.0, 5000.0))
    assert 0.003 <= small < mid < big
    assert _rate(model, LINK, 5e4, lam=0.5)[0] > _rate(model, LINK, 5e4, lam=2.0)[0]


def test_huge_sale_is_unfilled_and_lost(model):
    rate, r = _rate(model, LINK, 1e9)
    assert r.unfilled[LINK] > 900.0  # almost all of the 1000 USD
    assert rate > 0.9 and rate <= 1.0


def test_usdc_and_unknown_assets(model):
    r = model.impact(T, {im.USDC: (100.0, 100.0), OTHER: (1.0, 50.0)})
    assert r.cost == {im.USDC: 0.0, OTHER: 0.0}
    assert r.skipped == {im.USDC: 0.0, OTHER: 50.0}


def test_weth_flows_share_the_second_hop(model):
    alone, _ = _rate(model, im.WETH, 2000.0)
    with_link, _ = _rate(model, im.WETH, 2000.0, extra={LINK: (2e5, 1000.0)})
    assert with_link > alone  # LINK's hop-1 WETH pushes the WETH/USDC price further


def test_profile_uses_latest_mark(model):
    marks = model.ticks["mark_idx"]
    for t in (0, 11, 12, 13, int(marks[-1]) + 5):
        m = int(np.searchsorted(marks, t, side="right")) - 1
        assert marks[m] <= t and (m + 1 == len(marks) or marks[m + 1] > t)
