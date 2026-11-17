"""scripts/sim_gate.py: cổng §6b trên vị thế ngẫu nhiên + đường giá thật (offline, ~1 s)."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from liqex.ingest import price_path as pp
from tests.test_sim_fast import random_position
from tests.test_sim_path import _on_path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sim_gate.py"
spec = importlib.util.spec_from_file_location("sim_gate", SCRIPT)
sg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sg)

N_POS = 25


@pytest.fixture(scope="module")
def gate():
    path = pp.load("oct2025")
    if path.n_points < 100:
        pytest.skip("price path missing or truncated")
    rng = np.random.default_rng(7)
    positions = [_on_path(random_position(rng, (1.0, 1.25)), path) for _ in range(N_POS)]
    wei, _ = sg.run_wei(positions, path, log_every=0)
    fast, _, price0, ratios = sg.run_fast(positions, path, with_inputs=True)
    return positions, wei, fast, price0, ratios


def test_compare_agrees(gate):
    positions, wei, fast, price0, ratios = gate
    m = sg.compare(positions, wei, fast, price0=price0, ratios=ratios)["metrics"]
    assert m["n_liq_wei"] > 0
    assert m["n_mismatch"] == 0 and m["pass"]["count"]
    assert m["pass"]["debt_repaid"] and m["pass"]["bonus"]


def test_compare_flags_tampered_hf(gate):
    positions, wei, fast = gate[:3]
    bad = replace(fast, hf=fast.hf.copy())
    t, i = 3, 4
    bad.hf[t, i] *= 1.001
    rep = sg.compare(positions, wei, bad)
    assert not rep["metrics"]["pass"]["hf"] and rep["metrics"]["n_hf_bad"] >= 1
    assert rep["metrics"]["max_hf_rel"] >= 1e-3 - 1e-9
    assert any(v["user"] == sg.short(positions[i].user) for v in rep["violations"])


def test_replay_sizes_matches_run_path_hf(gate):
    positions, _, fast, price0, ratios = gate
    batch, _ = sg.fv.from_positions(positions)
    debt, coll = sg.replay_sizes(batch, price0, ratios)
    assert debt.shape == fast.hf.shape == coll.shape
    # bản chạy lại đi cùng quỹ đạo với run_path: HF hữu hạn (có nợ) đúng ở các ô có nợ > 0
    assert np.isfinite(fast.hf).any()
    assert ((debt > 0) == np.isfinite(fast.hf)).all()
    assert (coll >= 0).all()


def test_hf_scope_mask_thresholds():
    debt = np.array([[0.99, 1.0, 5.0, 5.0]])
    coll = np.array([[500.0, 500.0, 99.9, 100.0]])
    assert sg.hf_scope_mask(debt, coll).tolist() == [[False, True, False, True]]


def test_dev_criterion_excludes_dust_steps_only(gate):
    positions, wei, fast = gate[:3]
    T, N = fast.hf.shape
    t, i = 3, 4
    bad = replace(fast, hf=fast.hf.copy())
    bad.hf[t, i] *= 1.001
    big = (np.full((T, N), 1e3), np.full((T, N), 1e5))
    dust = (np.full((T, N), 1e3), np.full((T, N), 1e5))
    dust[1][t, i] = 50.0  # đúng ô bị sai nằm dưới ngưỡng thế chấp
    m_big = sg.compare(positions, wei, bad, sizes=big)["metrics"]
    m_dust = sg.compare(positions, wei, bad, sizes=dust)["metrics"]
    assert not m_big["pass"]["hf"] and not m_big["pass_dev"]["hf"]  # ô nằm trong phạm vi
    assert not m_dust["pass"]["hf"] and m_dust["pass_dev"]["hf"]  # gốc vẫn KHÔNG ĐẠT, lệch ĐẠT
    assert m_dust["max_hf_rel"] >= 1e-3 - 1e-9 and m_dust["max_hf_rel_dev"] <= sg.TOL_HF
    assert m_dust["hf_scope_frac"] < 1.0 and m_big["hf_scope_frac"] == 1.0


def test_no_sizes_dev_equals_original(gate):
    positions, wei, fast = gate[:3]
    m = sg.compare(positions, wei, fast)["metrics"]
    assert m["max_hf_rel_dev"] == m["max_hf_rel"] and m["pass_dev"] == m["pass"]


def test_report_is_json_serialisable(gate):
    positions, wei, fast, price0, ratios = gate
    rep = sg.compare(positions, wei, fast, price0=price0, ratios=ratios)
    assert json.loads(json.dumps(rep))["metrics"]["n_positions"] == N_POS


def test_hf_rel_error_treats_inf_pair_as_equal():
    f = np.array([[np.inf, 1.0], [2.0, 1.0]])
    w = np.array([[np.inf, 1.0], [2.0, 1.0 + 1e-3]])
    rel = sg.hf_rel_error(f, w)
    assert rel[0, 0] == 0 and rel[1, 0] == 0
    assert rel[1, 1] == pytest.approx(1e-3 / (1 + 1e-3))


def test_dust_assets_flags_tiny_balance(gate):
    p = gate[0][0]
    r0 = p.reserves[0]
    tiny = replace(p, reserves=(replace(r0, scaled_a_token_balance=1, scaled_variable_debt=0),))
    assert r0.symbol in sg.dust_assets(tiny)


def test_short_address():
    assert sg.short("0xd42992A0dd68CBc2dcac37C1b74881A746990958") == "0xd429…0958"
