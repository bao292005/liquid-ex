"""Price paths for the stress test, against a fake RPC (no network)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode

from liqex.chain.abi import selector
from liqex.config.addresses import USDC, WETH
from liqex.ingest import price_path as pp

ROOT = Path(__file__).resolve().parents[1]
SEL = "0x" + selector(pp.GET_ASSETS_PRICES).hex()
ASSETS = [pp.AssetSpec(WETH, "WETH", 18), pp.AssetSpec(USDC, "USDC", 6)]


class FakeRpc:
    """Answers ``getAssetsPrices`` with a deterministic price per (asset, block)."""

    def __init__(self, price=None, fail_after: int | None = None):
        self.calls: list[int] = []
        self.price = price or (lambda asset, block: 1000 + (block % 1000) + int(asset[-2:], 16))
        self.fail_after = fail_after

    def call(self, to: str, calldata: str, block: int) -> bytes:
        assert to == pp.ORACLE and calldata.startswith(SEL)
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise ConnectionError("simulated drop")
        self.calls.append(block)
        (assets,) = abi_decode(["address[]"], bytes.fromhex(calldata[10:]))
        return abi_encode(["uint256[]"], [[self.price(a, block) for a in assets]])


class NoRpc:
    def call(self, *a, **k):
        raise AssertionError("RPC must not be called")


def _script():
    spec = importlib.util.spec_from_file_location(
        "build_price_paths", ROOT / "scripts" / "build_price_paths.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _path(prices: dict[str, list[int]], start=100, step=10) -> pp.PricePath:
    n = max((len(v) for v in prices.values()), default=0)
    end = start + max(n - 1, 0) * step
    assets = {a: pp.AssetPath("X", 18, [str(p) for p in v]) for a, v in prices.items()}
    return pp.PricePath("t", start, end, step, pp.ORACLE, assets, start)


# -- grid ------------------------------------------------------------------


def test_grid_counts_match_plan():
    assert pp.plan_calls("oct2025") == 859
    assert pp.plan_calls("jan2026") == 1718
    assert pp.SCENARIOS["oct2025"] == (23_536_461, 23_557_920)
    assert pp.SCENARIOS["jan2026"] == (24_351_128, 24_394_065)


def test_grid_bounds_and_step():
    assert pp.grid(100, 150, 25) == [100, 125, 150]
    assert pp.grid(100, 149, 25) == [100, 125]
    assert pp.grid(100, 100, 25) == [100]
    assert pp.grid(100, 99, 25) == []
    with pytest.raises(ValueError):
        pp.grid(0, 10, 0)


def test_build_reads_each_grid_block_once():
    rpc = FakeRpc()
    path = pp.build_path(rpc, "t", 1000, 1100, 25, ASSETS)
    assert rpc.calls == [1000, 1025, 1050, 1075, 1100]
    assert path.blocks == rpc.calls and path.complete
    weth = path.asset(WETH)
    assert weth.prices[1] == str(rpc.price(WETH, 1025))
    assert all(isinstance(p, str) for p in weth.prices)


def test_limit_stops_early():
    rpc = FakeRpc()
    path = pp.build_path(rpc, "t", 1000, 1100, 25, ASSETS, limit=2)
    assert rpc.calls == [1000, 1025] and path.n_points == 2 and not path.complete


def test_wrong_length_answer_rejected():
    class Short(FakeRpc):
        def call(self, to, calldata, block):
            return abi_encode(["uint256[]"], [[1]])

    with pytest.raises(ValueError, match="2 assets"):
        pp.build_path(Short(), "t", 0, 10, 5, ASSETS)


def test_no_assets_rejected():
    with pytest.raises(ValueError):
        pp.build_path(FakeRpc(), "t", 0, 10, 5, [])


# -- save / load -----------------------------------------------------------


def test_save_load_roundtrip_keeps_big_ints(tmp_path):
    big = 2**200 + 12345
    rpc = FakeRpc(price=lambda a, b: big + b)
    path = pp.build_path(rpc, "oct2025", 10, 30, 10, ASSETS)
    file = pp.save(path, pp.file_for("oct2025", tmp_path))
    assert file == tmp_path / "oct2025.json"
    back = pp.load("oct2025", tmp_path)
    assert back == path
    assert int(back.asset(WETH).prices[2]) == big + 30
    keys = ["scenario", "start", "end", "step", "oracle", "assets", "source_block_registry"]
    assert set(back.to_dict()) == set(keys)
    assert not list(tmp_path.glob("*.tmp"))


def test_asset_lookup_case_insensitive():
    path = _path({WETH: [1, 2]})
    assert path.asset(WETH.lower()) is path.asset(WETH)


# -- ratios ----------------------------------------------------------------


def test_ratios_are_relative_to_first_point():
    path = _path({WETH: [4000_0000_0000, 3000_0000_0000, 4400_0000_0000]})
    assert pp.ratios(path, WETH) == [1.0, 0.75, 1.1]


def test_ratios_empty_and_single_point():
    assert pp.ratios(_path({WETH: []}), WETH) == []
    assert pp.ratios(_path({WETH: [123]}), WETH) == [1.0]
    assert _path({WETH: []}).blocks == []


def test_ratios_missing_or_zero_start():
    path = _path({WETH: [0, 5]})
    with pytest.raises(ValueError):
        pp.ratios(path, WETH)
    with pytest.raises(KeyError):
        pp.ratios(path, USDC)


def test_stablecoin_uses_real_path_not_one():
    path = _path({USDC: [1_0000_0000, 9700_0000]})
    assert pp.ratios(path, USDC) == [1.0, 0.97]


# -- asset mapping ---------------------------------------------------------


def test_map_position_assets_missing_value_pct():
    other = "0x" + "11" * 20
    path = _path({WETH: [10, 9], USDC: [1, 1]})
    m = pp.map_position_assets({WETH: 600.0, USDC: -200.0, other: 200.0}, path)
    covered, missing, pct = m
    assert covered == [WETH, USDC] and missing == [other]
    assert pct == pytest.approx(20.0)


def test_map_position_assets_edge_cases():
    path = _path({WETH: [10]})
    assert pp.map_position_assets({}, path) == ([], [], 0.0)
    assert pp.map_position_assets({WETH: 0.0}, path).missing_value_pct == 0.0
    empty = _path({WETH: []})
    assert pp.map_position_assets({WETH: 5.0}, empty) == ([], [WETH], 100.0)
    zero = _path({WETH: [0, 1]})
    assert pp.map_position_assets({WETH: 5.0}, zero).assets_missing == [WETH]


# -- resume ----------------------------------------------------------------


def test_resume_reads_only_missing_blocks(tmp_path):
    saved = []
    rpc = FakeRpc(fail_after=3)

    def checkpoint(p):
        saved.append(pp.save(p, tmp_path / "t.partial.json"))

    with pytest.raises(ConnectionError):
        pp.build_path(rpc, "t", 0, 100, 10, ASSETS, checkpoint=checkpoint, checkpoint_every=2)
    partial = pp.load_file(saved[-1])
    assert partial.n_points == 2

    rpc2 = FakeRpc()
    path = pp.build_path(rpc2, "t", 0, 100, 10, partial=partial)
    assert rpc2.calls == list(range(20, 101, 10))
    assert path.complete
    assert path == pp.build_path(FakeRpc(), "t", 0, 100, 10, ASSETS)


def test_resume_drops_torn_point_and_checks_window():
    partial = pp.build_path(FakeRpc(), "t", 0, 40, 10, ASSETS, limit=2)
    partial.asset(WETH).prices.append("999")  # half-written point
    path = pp.build_path(FakeRpc(), "t", 0, 40, 10, partial=partial)
    assert path.complete and path.asset(WETH).prices[2] != "999"
    other_window = pp.build_path(FakeRpc(), "t", 0, 40, 10, ASSETS, limit=1)
    with pytest.raises(ValueError):
        pp.build_path(FakeRpc(), "t", 0, 50, 10, partial=other_window)


def test_script_build_resumes_from_partial_file(tmp_path):
    mod = _script()
    start, _ = pp.SCENARIOS["oct2025"]
    out = mod.build("oct2025", FakeRpc(), 25, 3, ASSETS, tmp_path, out=lambda *_: None)
    assert out == tmp_path / "oct2025.partial.json"
    rpc = FakeRpc()
    mod.build("oct2025", rpc, 25, 5, None, tmp_path, out=lambda *_: None)
    assert rpc.calls == [start + 75, start + 100]
    assert pp.load_file(out).n_points == 5


# -- dry run ---------------------------------------------------------------


def test_dry_run_makes_no_rpc_call(capsys):
    mod = _script()

    def factory():
        raise AssertionError("dry run must not create an RPC client")

    assert mod.main(["--scenario", "all", "--dry-run"], rpc_factory=factory) == 0
    text = capsys.readouterr().out
    assert "859" in text and "1,718" in text and "2,577" in text
    assert "cần RPC để liệt kê tài sản" in text


def test_dry_run_with_static_assets_and_limit(capsys):
    mod = _script()
    rc = mod.main(
        ["--scenario", "oct2025", "--dry-run", "--limit", "10", "--assets", f"{WETH}:WETH:18"],
        rpc_factory=NoRpc,
    )
    assert rc == 0
    text = capsys.readouterr().out
    assert "10 getAssetsPrices calls" in text and "WETH" in text
