"""Quy tắc §3a–b prereg v3 trong scripts/sim_liquidators_v3.py: chia nửa R1, gộp cụm, ngưỡng 80%/8 loại."""

import sys
from pathlib import Path

import pytest
from eth_utils import keccak

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sim_liquidators_v3 as s

ADDRS = [f"0x{i:040x}" for i in range(1, 41)]


def test_half_matches_definition_and_is_case_insensitive():
    for a in ADDRS:
        want = "A" if keccak(bytes.fromhex(a[2:]))[-1] % 2 == 0 else "B"
        assert s.half_of(a) == want == s.half_of(a.upper().replace("0X", "0x"))
    assert {s.half_of(a) for a in ADDRS} == {"A", "B"}


def test_half_rejects_bad_address():
    with pytest.raises(ValueError):
        s.half_of("0x1234")


def test_clusters_merge_bots_sharing_an_eoa_transitively():
    pairs = [("0xb1", "0xe1"), ("0xb2", "0xe1"), ("0xb2", "0xe2"), ("0xb3", "0xe2"), ("0xb4", "0xe9")]
    cl = s.clusters(pairs)
    assert [c["bots"] for c in cl] == [["0xb1", "0xb2", "0xb3"], ["0xb4"]]
    assert cl[0]["eoas"] == ["0xe1", "0xe2"]


def test_clusters_one_bot_many_eoas_is_one_cluster():
    cl = s.clusters([("0xB1", "0xe1"), ("0xb1", "0xE2")])
    assert cl == [{"bots": ["0xb1"], "eoas": ["0xe1", "0xe2"]}]


def test_pick_types_stops_at_80_percent():
    counts = [("a", 50), ("b", 20), ("c", 10), ("d", 10), ("e", 10)]
    assert s.pick_types(counts) == ["a", "b", "c"]  # 50, 70, 80 ≥ 80%


def test_pick_types_cap_8_and_tie_order():
    counts = [(f"x{i:02d}", 1) for i in range(20)]
    got = s.pick_types(counts)
    assert got == [f"x{i:02d}" for i in range(8)]
    assert s.pick_types([("b", 5), ("a", 5)], share=0.5) == ["a"]


def test_route_threshold_50_percent():
    assert s.route([True, False, False]) == "KHO"
    assert s.route([True, False]) == "DEX"  # đúng 50% → không "< 50%"


def test_mode_min():
    assert s.mode_min([1, 1, 2, 2, 3]) == 1
    assert s.mode_min([2, 2, 1]) == 2
