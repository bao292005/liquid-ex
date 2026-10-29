"""scripts/stress_archetypes.py: vị thế mẫu, dry-run không đọc đường giá, kết quả tất định (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from liqex.ingest import price_path as pp

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "stress_archetypes.py"
spec = importlib.util.spec_from_file_location("stress_archetypes", SCRIPT)
sa = importlib.util.module_from_spec(spec)
sys.modules["stress_archetypes"] = sa  # dataclass cần module đã đăng ký
spec.loader.exec_module(sa)

USD8 = 10**8
LISTINGS = {
    "BlueChip": {a.lower() for a in (sa.WETH, sa.USDC, sa.WBTC, sa.WSTETH)},
    "Main": {a.lower() for a in (sa.WETH, sa.USDC, sa.WBTC, sa.WSTETH)},
    "LidoE": {sa.WSTETH.lower(), sa.WETH.lower()},
}


def fake_path(scenario: str, weth_mult: list[float]) -> pp.PricePath:
    n = len(weth_mult)
    flat = [1.0] * n

    def prices(base_usd: int, mult: list[float]) -> list[str]:
        return [str(round(base_usd * USD8 * m)) for m in mult]

    return pp.PricePath(
        scenario=scenario, start=1_000, end=1_000 + 25 * (n - 1), step=25, oracle="0x" + "00" * 20,
        assets={
            sa.WETH: pp.AssetPath("WETH", 18, prices(2_000, weth_mult)),
            sa.USDC: pp.AssetPath("USDC", 6, prices(1, flat)),
            sa.WBTC: pp.AssetPath("WBTC", 8, prices(100_000, weth_mult)),
            sa.WSTETH: pp.AssetPath("wstETH", 18, prices(2_400, weth_mult)),
        },
        source_block_registry=1_000,
    )  # fmt: skip


@pytest.fixture
def tmp_paths(tmp_path):
    crash = [1.0, 0.95, 0.70, 0.60, 0.80]
    for scenario in sa.SCENARIOS:
        pp.save(fake_path(scenario, crash), pp.file_for(scenario, tmp_path))
    return tmp_path


def test_archetypes_valid():
    ids = [a.id for a in sa.ARCHETYPES]
    assert 4 <= len(ids) <= 6 and len(set(ids)) == len(ids)
    for a in sa.ARCHETYPES:
        pos, under = a.build_v4()
        assert {h.reserve_id for h in pos.holdings} == set(under)
        assert under[0].lower() == a.collateral.lower() and under[1].lower() == a.debt.lower()
        assert any(h.is_borrowing and h.debt_ray() > 0 for h in pos.holdings)
        if a.build_v3 is not None:
            assert a.build_v3().market == "V3 Core"


def test_dry_run_reads_no_price_path(monkeypatch, capsys):
    def boom(*_a, **_k):
        raise AssertionError("dry-run must not read price paths")

    monkeypatch.setattr(pp, "load_file", boom)
    monkeypatch.setattr(pp, "load", boom)
    monkeypatch.setattr(sa, "load_listings", lambda *_: LISTINGS)
    assert sa.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert all(a.id in out for a in sa.ARCHETYPES) and all(s in out for s in sa.SCENARIOS)
    assert "LidoE/wstETH" in out


def test_eligible_configs_need_both_assets_listed():
    by_id = {a.id: a for a in sa.ARCHETYPES}
    eth = [c.label for c in sa.eligible_configs(by_id["eth_usdc_hf12"], LISTINGS)]
    assert eth == [sa.BLUECHIP_WETH.label, sa.MAIN_WETH.label]  # LidoE lists no USDC
    wst = [c.label for c in sa.eligible_configs(by_id["wsteth_weth_hf12"], LISTINGS)]
    assert sa.LIDO_E_WSTETH.label in wst and len(wst) == 3


def test_run_all_is_deterministic(tmp_paths):
    a = sa.run_all(tmp_paths, LISTINGS)
    b = sa.run_all(tmp_paths, LISTINGS)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_fake_crash_liquidates_only_the_thin_position(tmp_paths):
    res = sa.run_all(tmp_paths, LISTINGS)["scenarios"]["oct2025"]["archetypes"]
    hf12 = res["eth_usdc_hf12"]["rows"]
    assert all(r["liquidated"] for r in hf12 if not r["infeasible"])
    assert {r["kind"] for r in hf12} == {sa.KIND_OWN, sa.KIND_V3, sa.KIND_ASSUMED}
    assert all(r["first_block"] == 1_050 for r in hf12)  # first grid point with ETH at 0.70
    assert all(r["missing_value_pct"] == 0.0 for r in hf12)
    assert not any(r["liquidated"] for r in res["eth_usdc_hf20"]["rows"])


def test_v3_close_factor_caps_first_repayment(tmp_path):
    # ETH at 0.82: HF = 1.2 * 0.82 = 0.984, between 0.95 and 1, so V3's close factor is 50%.
    pp.save(fake_path("oct2025", [1.0, 0.82]), pp.file_for("oct2025", tmp_path))
    rows = sa.run_all(tmp_path, LISTINGS)["scenarios"]["oct2025"]["archetypes"]["eth_usdc_hf12"]["rows"]
    v3 = next(r for r in rows if r["rules"] == "v3")
    main = next(r for r in rows if r["kind"] == sa.KIND_OWN)
    debt0 = int(10 * 2_000 * 8_300 / 10_000 / 1.2)
    assert v3["debt_repaid_usd"] <= debt0 * 0.5 + 1e-6  # V3 close factor 50%
    assert main["bonus_lost_usd"] >= main["protocol_fee_usd"] > 0  # bonus includes the fee


def test_infeasible_spoke_is_reported_not_dropped(tmp_paths):
    rows = sa.run_all(tmp_paths, LISTINGS)["scenarios"]["jan2026"]["archetypes"]["wsteth_weth_hf12"]["rows"]
    bad = [r for r in rows if r["infeasible"]]
    assert len(bad) == 1 and bad[0]["spoke"] == sa.MAIN_WETH.label and "infeasible" in bad[0]["reason"]
    assert len(rows) == 4  # own + 3 spokes


def test_missing_path_file_is_noted_and_markdown_renders(tmp_path):
    pp.save(fake_path("oct2025", [1.0, 0.7, 0.8]), pp.file_for("oct2025", tmp_path))
    res = sa.run_all(tmp_path, LISTINGS)
    assert "error" in res["scenarios"]["jan2026"] and "archetypes" in res["scenarios"]["oct2025"]
    md = sa.render_markdown(res)
    assert "### oct2025" in md and "### jan2026" in md and "thiếu" in md


def test_load_listings_reads_small_params_file(tmp_path):
    f = tmp_path / "v4_params.json"
    f.write_text(json.dumps({"spokes": [{"spoke": "Main", "reserves": [{"underlying": "0xAbC"}]}]}))
    assert sa.load_listings(f) == {"Main": {"0xabc"}}
