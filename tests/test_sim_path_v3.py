"""run_path_v3 (prereg-montecarlo-v3 §2h, §5): M = 1 trùng run_path_v2; cơ chế cạnh tranh."""

from __future__ import annotations

import numpy as np
import pytest

from liqex.sim import competition as cp
from liqex.sim import run_path as rp
from liqex.sim.agents import Liquidator
from tests.test_sim_path_v2 import _linear_impact, _setup


def assert_same_as_v2(v2: rp.PathRunV2, v3: cp.PathRunV3) -> None:
    np.testing.assert_array_equal(v3.blocks, v2.blocks)
    np.testing.assert_array_equal(v3.hf, v2.hf)
    for ev2, ev3 in ((v2.events, v3.events), (v2.min_events, v3.min_events)):
        for key in rp.EVENT_KEYS_V2:
            np.testing.assert_array_equal(ev3[key], ev2[key], err_msg=key)
    np.testing.assert_array_equal(v3.refused, v2.refused)
    np.testing.assert_array_equal(v3.hanging_debt_usd, v2.hanging_debt_usd)
    np.testing.assert_array_equal(v3.dust_debt_usd, v2.dust_debt_usd)


@pytest.mark.parametrize(("k", "pi", "rate"), [(0, 0.0, None), (3, 0.5, 3e-9), (7, 5.0, 1e-8), (0, 1.0, 3e-9)])
def test_single_dex_type_equals_v2(k, pi, rate):
    b, p, ratios = _setup(n_t=30)
    E = 1000 + 10 * np.arange(len(ratios))
    liq = Liquidator(g=1.0, delay=k, min_profit=pi, impact=None if rate is None else _linear_impact(rate))
    v2 = rp.run_path_v2(b, p, E, ratios, liquidator=liq)
    one = [cp.LiqType("x", k, cp.DEX, np.inf, 0.0, 20)]
    v3 = cp.run_path_v3(b, p, E, ratios, types=one, liquidator=liq)
    assert len(v2.events["pos"]) > 20
    assert_same_as_v2(v2, v3)
    assert (v3.events["type"] == 0).all() and (v3.events["prio_fee_usd"] == 0).all()


def test_single_kho_type_equals_v2_without_impact():
    """Cổng v3-b dạng nhỏ: KHO, I = ∞ có hook impact vẫn = v2 không impact (impact 0, không cộng V)."""
    b, p, ratios = _setup(n_t=30)
    E = 1000 + 10 * np.arange(len(ratios))
    v2 = rp.run_path_v2(b, p, E, ratios, liquidator=Liquidator())
    one = [cp.LiqType("kho", 0, cp.KHO, np.inf, 0.0, 20)]
    v3 = cp.run_path_v3(b, p, E, ratios, types=one, liquidator=Liquidator(impact=_linear_impact(1e-7)))
    assert_same_as_v2(v2, v3)
    assert v3.events["impact_usd"].sum() == 0.0


def test_rescue_equals_v2():
    b, p, ratios = _setup(n_t=30)
    E = 1000 + 40 * np.arange(len(ratios))
    bor = rp.Borrower(p=0.5, r=25)
    liq = Liquidator(g=0.2, delay=7)
    v2 = rp.run_path_v2(b, p, E, ratios, liquidator=liq, borrower=bor, rng=np.random.default_rng(3))
    one = [cp.LiqType("x", 7, cp.DEX, np.inf, 0.0, 20)]
    v3 = cp.run_path_v3(b, p, E, ratios, types=one, liquidator=liq, borrower=bor, rng=np.random.default_rng(3))
    assert v2.topup_usd.sum() > 0
    assert_same_as_v2(v2, v3)


def _c3():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import sim_calibrate_v3

    return sim_calibrate_v3


def test_calibrate_v3_sha_both_lists_and_grid():
    c3 = _c3()
    assert len(c3.grid()) == 12
    sha = c3.check_sha_all()
    assert sha["ok"], sha["mismatch"]
    assert (sha["n_v2"], sha["n_v3"]) == (18, 4)


def test_calibrate_v3_choose_and_pass_rule():
    c3 = _c3()
    ok = {"all": True}
    rows = [{"L": 0.3, "G_plus_pi": 0.5, "lam": 2.0, "criteria": ok},
            {"L": 0.3, "G_plus_pi": 0.5, "lam": 0.5, "criteria": ok},
            {"L": 0.3, "G_plus_pi": 2.5, "lam": 1.0, "criteria": ok}]  # fmt: skip
    assert c3.choose(rows)["lam"] == 0.5
    assert c3.passed(rows[0]) and not c3.passed({"L": 0.425, "criteria": ok})
    assert not c3.passed({"L": 0.1, "criteria": {"all": False}})


def test_calibrate_v3_refuses_jan2026_and_half_b_targets():
    c3 = _c3()
    with pytest.raises(SystemExit):
        c3.main(["--era", "jan2026"])
    import json

    d = json.loads(c3.LIQ_JSON.read_text())
    a, b = c3.targets_half(set(d["users_A"])), c3.targets_half(set(d["users_B"]))
    assert (a["n_obs"], len(a["users_obs"]), b["n_obs"], len(b["users_obs"])) == (468, 315, 448, 314)
