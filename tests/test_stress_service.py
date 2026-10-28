"""Stress service (M23): hand-built price paths and positions, no network."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from liqex.copilot import stress_service as ss
from liqex.engine.v4_account import account
from liqex.ingest import price_path as pp
from liqex.ingest.price_path import AssetPath, PricePath

USD8 = 10**8
CRASH = [1.0, 0.95, 0.70, 0.60, 0.55, 0.80]
USER = "0x" + "11" * 20


def make_path(include_usdc: bool = True, include_weth: bool = True, scenario: str = "oct2025") -> PricePath:
    assets = {}
    if include_weth:
        assets[ss.WETH] = AssetPath("WETH", 18, [str(round(1_000 * USD8 * m)) for m in CRASH])
    if include_usdc:
        assets[ss.USDC] = AssetPath("USDC", 6, [str(USD8)] * len(CRASH))
    return PricePath(
        scenario=scenario, start=1_000, end=1_000 + 25 * (len(CRASH) - 1), step=25,
        oracle="0x" + "00" * 20, assets=assets, source_block_registry=1_000,
    )  # fmt: skip


class FakeRpc:
    def block_number(self) -> int:
        return 777


def wallet_position(sample: str = "eth_usdc_hf12", verified: bool = True):
    pos, _ = ss.sample_position(sample)
    pos = replace(pos, spoke="Main", user=USER, block=777)
    return replace(pos, chain=account(pos)) if verified else pos


def make_deps(tmp_path, *, path: PricePath | None = None, positions: Any = None, params: bool = True):
    if path is not None:
        pp.save(path, pp.file_for(path.scenario, tmp_path))
    if params:
        reserves = [
            {"spoke": "Main", "reserve_id": 0, "underlying": ss.WETH},
            {"spoke": "Main", "reserve_id": 1, "underlying": ss.USDC},
        ]
        (tmp_path / "v4_params.json").write_text(json.dumps({"spokes": [{"spoke": "Main", "reserves": reserves}]}))
    return SimpleNamespace(
        get_rpc=lambda: FakeRpc(),
        read_wallet=lambda rpc, address, block: positions if positions is not None else [],
        data_dir=tmp_path,
        price_path_dir=tmp_path,
    )


def run_sample(tmp_path, sample="eth_usdc_hf12", **kw):
    deps = make_deps(tmp_path, path=kw.pop("path", None) or make_path())
    return ss.stress_view(sample=sample, scenario="oct2025", deps=deps, **kw)


# --------------------------------------------------------------------------- schema


def test_view_has_the_f3_schema(tmp_path):
    v = run_sample(tmp_path)
    assert {"scenario", "path_summary", "runs", "assumptions", "limits", "warn_missing"} <= set(v)
    assert {"id", "start_block", "end_block", "step", "assets_covered", "assets_missing", "missing_value_pct"} <= set(
        v["scenario"]
    )
    run = v["runs"][0]
    assert {"rules", "label_kind", "events", "hf_series", "totals"} <= set(run)
    assert run["rules"] == "v4" and len(run["hf_series"]) == len(CRASH)
    json.dumps(v)  # serialisable


def test_crash_liquidates_the_sample_and_first_block_is_on_the_grid(tmp_path):
    t = run_sample(tmp_path)["runs"][0]["totals"]
    assert t["n_liquidations"] >= 1
    assert t["first_liquidation_block"] in (1_050, 1_075, 1_100)
    assert t["min_hf"] is not None and t["protocol_fee_usd"] <= t["bonus_lost_usd"]


def test_flat_or_calm_path_gives_no_events_for_a_safe_sample(tmp_path):
    v = run_sample(tmp_path, sample="eth_usdc_hf20")
    assert v["runs"][0]["totals"]["n_liquidations"] == 0  # HF 2.0 * 0.55 stays above 1
    assert v["runs"][0]["totals"]["min_hf"] == pytest.approx(1.1, abs=0.01)
    calm = make_path()
    calm.assets[ss.WETH].prices[:] = [str(1_000 * USD8)] * len(CRASH)
    assert run_sample(tmp_path, sample="eth_usdc_hf12", path=calm)["runs"][0]["events"] == []


def test_same_input_same_output(tmp_path):
    assert run_sample(tmp_path) == run_sample(tmp_path)


# --------------------------------------------------------------------------- missing value


def test_full_path_has_no_missing_value_and_no_warning(tmp_path):
    v = run_sample(tmp_path)
    assert v["scenario"]["missing_value_pct"] == 0
    assert v["scenario"]["assets_missing"] == [] and v["warn_missing"] is False
    assert v["scenario"]["assets_covered"] == ["USDC", "WETH"]


def test_missing_asset_counts_its_share_and_warns_above_20(tmp_path):
    v = run_sample(tmp_path, sample="eth_usdc_hf15", path=make_path(include_usdc=False))
    pct = v["scenario"]["missing_value_pct"]
    assert 20 < pct < 100 and v["warn_missing"] is True
    assert v["scenario"]["assets_missing"] == ["USDC"] and v["scenario"]["assets_covered"] == ["WETH"]
    assert v["runs"][0]["missing_value_pct"] == pytest.approx(pct)


def test_warning_threshold_is_20_percent(tmp_path):
    assert ss.STRESS_MISSING_WARN_PCT == 20
    v = run_sample(tmp_path, path=make_path(include_weth=False))
    assert v["scenario"]["missing_value_pct"] > 20 and v["warn_missing"] is True


# --------------------------------------------------------------------------- errors


def test_missing_price_path_file_names_the_script(tmp_path):
    deps = make_deps(tmp_path)
    with pytest.raises(ss.StressError) as e:
        ss.stress_view(sample="eth_usdc_hf12", scenario="oct2025", deps=deps)
    assert e.value.code == "price_path_missing" and "build_price_paths.py" in e.value.message


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"scenario": "nope", "sample": "eth_usdc_hf12"}, "bad_scenario"),
        ({"scenario": "oct2025", "sample": "nope"}, "bad_sample"),
        ({"scenario": "oct2025"}, "bad_args"),
        ({"scenario": "oct2025", "sample": "eth_usdc_hf12", "address": USER}, "bad_args"),
    ],
)
def test_bad_requests_are_refused(tmp_path, kw, code):
    deps = make_deps(tmp_path, path=make_path())
    with pytest.raises(ss.StressError) as e:
        ss.stress_view(deps=deps, **kw)
    assert e.value.code == code


# --------------------------------------------------------------------------- wallet


def test_wallet_run_is_derived_and_matched_by_address(tmp_path):
    deps = make_deps(tmp_path, path=make_path(), positions=[wallet_position()])
    v = ss.stress_view(address=USER, scenario="oct2025", deps=deps)
    assert v["block"] == 777 and v["runs"][0]["label_kind"] == "derived"
    assert "matched_by_symbol" not in v["runs"][0]["flags"]
    assert v["scenario"]["missing_value_pct"] == 0


def test_wallet_filters_by_spoke_and_refuses_empty_or_unverified(tmp_path):
    path = make_path()
    for positions, spoke, code in (
        ([], None, "no_position"),
        ([wallet_position()], "BlueChip", "no_position"),
        ([wallet_position(verified=False)], None, "unverified"),
    ):
        deps = make_deps(tmp_path, path=path, positions=positions)
        with pytest.raises(ss.StressError) as e:
            ss.stress_view(address=USER, spoke=spoke, scenario="oct2025", deps=deps)
        assert e.value.code == code


def test_wallet_needs_the_v4_params_snapshot(tmp_path):
    deps = make_deps(tmp_path, path=make_path(), positions=[wallet_position()], params=False)
    with pytest.raises(ss.StressError) as e:
        ss.stress_view(address=USER, scenario="oct2025", deps=deps)
    assert e.value.code == "data_missing"


# --------------------------------------------------------------------------- compare + extras


def test_compare_spokes_adds_assumed_runs(tmp_path):
    v = run_sample(tmp_path, compare_spokes=True)
    assert len(v["runs"]) == 1 + 3
    assert all(r["label_kind"] == "assumed" for r in v["runs"][1:])
    assert all("assumed" in r["flags"] for r in v["runs"][1:])
    text = " ".join(v["assumptions"])
    assert "26,170,919" in text and "mọi tài sản" in text


def test_wallet_compare_keeps_own_run_derived(tmp_path):
    deps = make_deps(tmp_path, path=make_path(), positions=[wallet_position()])
    v = ss.stress_view(address=USER, scenario="oct2025", compare_spokes=True, deps=deps)
    assert [r["label_kind"] for r in v["runs"]] == ["derived", "assumed", "assumed", "assumed"]


def test_assumptions_state_fee_inclusion_and_sample_nature(tmp_path):
    text = " ".join(run_sample(tmp_path)["assumptions"])
    assert "protocol_fee_usd" in text and "bonus_usd" in text and "dựng tay" in text


def test_path_summary_reports_the_trough(tmp_path):
    summ = run_sample(tmp_path)["path_summary"]
    weth = next(a for a in summ["assets"] if a["symbol"] == "WETH")
    assert weth["trough_change_pct"] == pytest.approx(-45.0) and weth["trough_block"] == 1_100
    assert weth["final_change_pct"] == pytest.approx(-20.0) and summ["complete"] is True
