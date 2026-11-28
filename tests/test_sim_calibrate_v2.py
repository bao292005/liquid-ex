"""scripts/sim_calibrate_v2.py: kiểm sha256 "CHỐT v2", từ chối era ≠ oct2025, lưới 60, quy tắc đồng hạng §5."""

from __future__ import annotations

import hashlib
import importlib.util
import math
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sim_calibrate_v2.py"
spec = importlib.util.spec_from_file_location("sim_calibrate_v2", SCRIPT)
cal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cal)


def _prereg(tmp: Path, files: dict[str, bytes], wrong: str | None = None) -> Path:
    lines = []
    for rel, data in files.items():
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp / rel).write_bytes(data)
        h = hashlib.sha256(b"khac" if rel == wrong else data).hexdigest()
        lines.append(f"{h}  {rel}")
    p = tmp / "prereg.md"
    p.write_text("# x\n\n## CHỐT v2 (ngày)\n```\n" + "\n".join(lines) + "\n```\nhết\n")
    return p


def test_sha_ok_and_mismatch(tmp_path):
    files = {"data/a.json": b"a", "data/b.csv": b"bb"}
    ok = cal.check_sha(_prereg(tmp_path, files), tmp_path, n_expected=2)
    assert ok == {"ok": True, "n": 2, "mismatch": []}
    bad = cal.check_sha(_prereg(tmp_path, files, wrong="data/b.csv"), tmp_path, n_expected=2)
    assert not bad["ok"] and [f for f, _ in bad["mismatch"]] == ["data/b.csv"]


def test_sha_missing_file_and_wrong_count(tmp_path):
    p = _prereg(tmp_path, {"data/a.json": b"a"})
    (tmp_path / "data/a.json").unlink()
    r = cal.check_sha(p, tmp_path, n_expected=18)
    assert not r["ok"]
    assert {f for f, _ in r["mismatch"]} == {"<prereg>", "data/a.json"}


def test_real_prereg_lists_18_files():
    want = cal.prereg_sha()
    assert len(want) == cal.N_SHA == 18
    assert "data/sim_event_path_oct2025.npz" in want and "data/cohort_cascade_oct2025_final.jsonl" in want


@pytest.mark.parametrize("era", ["jan2026", "control_dec2025", ""])
def test_refuses_other_eras(era):
    with pytest.raises(SystemExit, match="Từ chối"):
        cal.require_era(era)
    with pytest.raises(SystemExit, match="Từ chối"):  # main dừng trước khi đọc dữ liệu
        cal.main(["--era", era, "--smoke"])


def test_grid_is_prereg_s5():
    g = cal.grid()
    assert len(g) == len(set(g)) == 60
    assert {k for k, _, _ in g} == {0, 1, 2, 5, 10}
    assert {c for _, c, _ in g} == {0.0, 0.5, 2.5, 5.0}
    assert {lam for _, _, lam in g} == {0.5, 1.0, 2.0}


def _row(L, k, c, lam):
    return {"L": L, "k": k, "G_plus_pi": c, "lam": lam}


def test_choose_min_L_then_tiebreak():
    rows = [_row(0.4, 0, 0.0, 1.0), _row(0.3, 10, 5.0, 2.0), _row(math.inf, 0, 0.0, 1.0)]
    assert cal.choose(rows) is rows[1]  # L nhỏ nhất thắng, bất kể k/c/λ
    tie = [_row(0.3, 2, 0.0, 1.0), _row(0.3, 1, 5.0, 2.0)]
    assert cal.choose(tie)["k"] == 1  # k nhỏ hơn
    tie = [_row(0.3, 1, 2.5, 1.0), _row(0.3, 1, 0.5, 2.0)]
    assert cal.choose(tie)["G_plus_pi"] == 0.5  # rồi G+π nhỏ hơn
    tie = [_row(0.3, 1, 0.5, 2.0), _row(0.3, 1, 0.5, 1.0), _row(0.3, 1, 0.5, 0.5)]
    assert cal.choose(tie)["lam"] == 1.0  # rồi λ gần 1
    tie = [_row(0.3, 1, 0.5, 2.0), _row(0.3, 1, 0.5, 0.5)]
    assert cal.choose(tie)["lam"] == 0.5  # |λ−1|: 0.5 gần 1 hơn 2


def test_check_targets_rejects_drift():
    cal.check_targets({"n_obs": 916, "xb_obs": 3_880_701.6, "repaid_obs": 122_257_883.0})
    with pytest.raises(SystemExit):
        cal.check_targets({"n_obs": 915, "xb_obs": 3_880_701.6, "repaid_obs": 122_257_883.0})
