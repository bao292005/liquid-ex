"""Scenario generator (prereg §6): stationary block bootstrap of joint log-returns, offline."""

from __future__ import annotations

import numpy as np
import pytest

from liqex.ingest import price_path as pp
from liqex.sim import scenarios as sc


@pytest.fixture(scope="module")
def src():
    paths = []
    for name in ("oct2025", "jan2026"):
        try:
            p = pp.load(name)
        except FileNotFoundError:
            continue
        if p.n_points >= 100:
            paths.append(p)
    if not paths:
        pytest.skip("no price path on disk")
    assets = sorted(paths[0].assets)
    return paths, assets, sc.pooled_returns(paths, assets)


def test_returns_shape_and_missing_is_zero(src):
    paths, assets, r = src
    assert r.shape == (sum(p.n_points - 1 for p in paths), len(assets))
    assert np.isfinite(r).all()
    fake = "0x000000000000000000000000000000000000dEaD"
    r2 = sc.log_returns(paths[0], [*assets[:2], fake])
    assert (r2[:, 2] == 0).all()
    assert sc.missing_share(paths[0], [*assets[:3], fake]) == pytest.approx(0.25)


def test_same_seed_same_scenario(src):
    r = src[2]
    a, b = sc.scenario_ratios(r, 5), sc.scenario_ratios(r, 5)
    np.testing.assert_array_equal(a, b)
    assert not np.array_equal(a, sc.scenario_ratios(r, 6))
    assert a.shape == (sc.HORIZON, r.shape[1])
    assert (a[0] == 1).all() and (a > 0).all()


def test_alpha_scales_log_returns(src):
    r = src[2]
    one, two = sc.scenario_ratios(r, 3), sc.scenario_ratios(r, 3, alpha=2.0)
    np.testing.assert_allclose(np.log(two), 2 * np.log(one), atol=1e-12)


def test_block_length_mean(src):
    rng = np.random.default_rng(1)
    idx = sc.bootstrap_index(5000, 200_000, 12, rng)
    breaks = np.flatnonzero(np.diff(idx) != 1) + 1  # wrap 4999 -> 0 also counts as a break
    mean_len = 200_000 / (breaks.size + 1)
    assert mean_len == pytest.approx(12, rel=0.05)
    assert idx.min() >= 0 and idx.max() < 5000


def test_alpha_one_keeps_return_distribution(src):
    r = src[2]
    drawn = np.concatenate([np.diff(np.log(sc.scenario_ratios(r, s)), axis=0) for s in range(200)])
    moving = r.std(axis=0) > 0
    sd_src, sd_sim = r.std(axis=0)[moving], drawn.std(axis=0)[moving]
    np.testing.assert_allclose(sd_sim, sd_src, rtol=0.15)
    # Means are tiny next to the spread: compare in units of the source sd.
    gap = np.abs(drawn.mean(axis=0) - r.mean(axis=0))[moving] / sd_src
    assert gap.max() < 0.05
    # Cross-asset correlation kept (same row drawn for every asset).
    c_src, c_sim = np.corrcoef(r[:, moving].T), np.corrcoef(drawn[:, moving].T)
    assert np.nanmax(np.abs(c_src - c_sim)) < 0.1
