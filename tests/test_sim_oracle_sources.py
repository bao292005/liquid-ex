"""liqex.sim.oracle_sources: giá từ answers theo công thức nhóm, với cây tự dựng (offline)."""

import json

import pytest

from liqex.sim import oracle_sources as os_


def proxy(agg, desc="X / USD", dec=8):
    return {"address": "0xp" + agg, "kind": "chainlink_proxy", "aggregator": agg,
            "probes": {"description()": desc, "decimals()": dec}, "children": {}}  # fmt: skip


def node(kind, probes, **children):
    return {"address": "0xn" + kind, "kind": kind, "probes": probes, "children": children}


ETH, BTC, USDC, EUR, EURC, SKY = "e", "b", "u", "eu", "ec", "s"


def test_chainlink_proxy():
    assert os_.price(proxy(ETH), {ETH: 4_000_00000000}) == 4_000_00000000


def test_capo_stable_cap_from_getter_and_storage():
    n = node("capo_stable", {"getPriceCap()": 104000000}, **{"ASSET_TO_USD_AGGREGATOR()": proxy(USDC)})
    assert os_.price(n, {USDC: 99_990000}) == 99_990000
    assert os_.price(n, {USDC: 110_000000}) == 104000000
    old = node("capo_stable", {"getPriceCap()": "revert", "storage[2]": 103000000},
               **{"ASSET_TO_USD_AGGREGATOR()": proxy(USDC)})  # fmt: skip
    assert os_.price(old, {USDC: 105_000000}) == 103000000
    assert os_.formula(old) == "min(X / USD, 103000000)"


def test_capo_stable_base_eurc():
    n = node("capo_stable_base", {"getPriceCapRatio()": 104000000, "RATIO_DECIMALS()": 8},
             **{"ASSET_TO_USD_AGGREGATOR()": proxy(EURC), "BASE_TO_USD_AGGREGATOR()": proxy(EUR)})  # fmt: skip
    # cap = 1.17 × 1.04 = 1.2168
    assert os_.price(n, {EURC: 1_17000000, EUR: 1_17000000}) == 1_17000000
    assert os_.price(n, {EURC: 1_30000000, EUR: 1_17000000}) == 1_21680000
    # chia làm tròn xuống: 100000001 × 1.04 = 104000001.04 -> 104000001
    assert os_.price(n, {EURC: 2_00000000, EUR: 1_00000001}) == 104000001
    assert os_.group(n) == "A"


def test_capo_ratio_default_and_override():
    n = node("capo_ratio", {"getRatio()": 1_2000_0000_0000_0000_00, "RATIO_DECIMALS()": 18,
                            "RATIO_PROVIDER()": "0xr"},
             **{"BASE_TO_USD_AGGREGATOR()": proxy(ETH)})  # fmt: skip
    n["address"] = "0xadapter"
    assert os_.price(n, {ETH: 3_000_00000000}) == 3_600_00000000
    assert os_.price(n, {ETH: 3_000_00000000}, {"0xadapter": 10**18}) == 3_000_00000000
    # 3 × 1.000000000000000001 -> làm tròn về 3
    assert os_.price(n, {ETH: 3}, {"0xadapter": 10**18 + 1}) == 3
    assert os_.group(n) == "C"
    assert os_.group(n, ratio_continuous=True) == "D"


def test_peg_to_base_wbtc_rounding_and_nonpositive():
    n = node("peg_to_base", {"DECIMALS()": 8},
             **{"ASSET_TO_PEG()": proxy("wb", "WBTC / BTC"), "PEG_TO_BASE()": proxy(BTC, "BTC / USD")})  # fmt: skip
    # 0.99950001 × 100000.00000001 = 99950.0010099... -> 9995000100995 (8 số lẻ, floor)
    assert os_.price(n, {"wb": 99950001, BTC: 100_000_00000001}) == 99950001 * 100_000_00000001 // 10**8
    assert os_.price(n, {"wb": 0, BTC: 100_000_00000000}) == 0
    assert os_.price(n, {"wb": 1, BTC: -5}) == 0
    assert os_.aggregators(n) == ["wb", BTC]
    assert os_.group(n) == "B"
    assert os_.formula(n) == "(WBTC / BTC) × (BTC / USD)"


def test_peg_to_base_mixed_decimals():
    # LDO/ETH 18 số lẻ × ETH/USD 8 số lẻ -> 8 số lẻ: chia 10^18
    n = node("peg_to_base", {"decimals()": 8},
             **{"ASSET_TO_PEG()": proxy("l", dec=18), "PEG_TO_BASE()": proxy(ETH)})  # fmt: skip
    assert os_.price(n, {"l": 25 * 10**13, ETH: 4_000_00000000}) == 1_00000000


def test_sky_conversion_mkr():
    n = node("sky_conversion", {"0x14a8bd0d": 24000, "0x6b6f4a9d": 2 * 10**16},
             **{"0x3179e7f0": proxy(SKY, "SKY / USD")})  # fmt: skip
    # 0.05 × 24000 × 0.98 = 1176
    assert os_.price(n, {SKY: 5_000000}) == 1176_00000000
    assert os_.formula(n) == "(SKY / USD) × 24000 × (1 − 0.02)"
    assert os_.group(n) == "A"


def test_fixed_group_e_and_pendle_raises():
    fixed = node("fixed_or_unknown", {"latestAnswer()": 1_00000000})
    assert os_.price(fixed, {}) == 1_00000000
    assert os_.group(fixed) == "E"
    assert os_.aggregators(fixed) == []
    pt = node("pendle", {"MATURITY()": 1}, **{"ASSET_TO_USD_AGGREGATOR()": proxy(USDC)})
    assert os_.group(pt) == "D"
    with pytest.raises(ValueError):
        os_.price(pt, {USDC: 1_00000000})


def test_aggregators_dedup_and_missing_answer():
    n = node("peg_to_base", {"DECIMALS()": 8},
             **{"ASSET_TO_PEG()": proxy(ETH), "PEG_TO_BASE()": proxy(ETH)})  # fmt: skip
    assert os_.aggregators(n) == [ETH]
    with pytest.raises(KeyError):
        os_.price(proxy(BTC), {ETH: 1})


def test_sdiv_truncates_toward_zero():
    assert os_._sdiv(7, 2) == 3
    assert os_._sdiv(-7, 2) == -3
    assert os_._sdiv(7, -2) == -3


def test_load(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"scenarios": {"oct2025": {"assets": {}}}}))
    assert os_.load(f) == {"scenarios": {"oct2025": {"assets": {}}}}
