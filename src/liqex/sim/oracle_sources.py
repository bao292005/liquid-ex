"""Cây nguồn giá AaveOracle (prereg v2 §3b) và giá một tài sản từ answers các feed thành phần.

``data/sim_oracle_sources.json`` do ``scripts/sim_oracle_sources.py`` ghi. Mỗi nút cây::

    {address, kind, probes: {hàm: giá trị | "revert"}, children: {hàm địa chỉ: nút}, aggregator?}

``kind``: ``chainlink_proxy`` (giá = answer aggregator sau proxy), ``capo_stable`` (min(answer, cap)),
``capo_ratio`` (feed gốc × tỷ giá / 10^RATIO_DECIMALS, tỷ giá đã cap), ``peg_to_base`` (tích hai feed,
làm tròn xuống như adapter), ``pendle`` (chiết khấu theo thời gian – liên tục, nhóm D),
``capo_stable_base`` (EURC: min(answer, feed gốc × getPriceCapRatio/10^RATIO_DECIMALS)),
``sky_conversion`` (MKR jan2026: SKY/USD × hệ số × (1 − phí)),
``fixed_or_unknown`` (giá cố định = latestAnswer đọc được).

Mọi phép chia là chia nguyên làm tròn về 0 như Solidity (giá dương nên = floor).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

SOURCES_FILE = Path(__file__).resolve().parents[3] / "data" / "sim_oracle_sources.json"
GROUPS = ("A", "B", "C", "D", "E")


def load(file: Path = SOURCES_FILE) -> dict:
    return json.loads(Path(file).read_text())


def _child(node: dict, fn: str) -> dict:
    return node["children"][fn]


def _decimals(node: dict) -> int:
    p = node["probes"]
    d = p.get("decimals()", "revert")
    return int(p["DECIMALS()"] if d == "revert" else d)


def _sdiv(a: int, b: int) -> int:
    """Chia nguyên làm tròn về 0 (Solidity int256)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def price(
    node: dict,
    answers: Mapping[str, int],
    ratios: Mapping[str, int] | None = None,
) -> int:
    """Giá (đơn vị của nút, AaveOracle V3: 8 số lẻ USD) từ answers các aggregator.

    ``answers``: aggregator (chữ thường) -> answer thô. ``ratios``: địa chỉ adapter ``capo_ratio``
    (chữ thường) -> tỷ giá thô đã cap; thiếu thì dùng ``getRatio()`` đọc lúc dựng cây.
    """
    kind = node["kind"]
    p = node["probes"]
    if kind == "chainlink_proxy":
        return int(answers[node["aggregator"]])
    if kind == "capo_stable":
        base = price(_child(node, "ASSET_TO_USD_AGGREGATOR()"), answers, ratios)
        return min(base, price_cap(node))
    if kind == "capo_stable_base":
        asset = price(_child(node, "ASSET_TO_USD_AGGREGATOR()"), answers, ratios)
        base = price(_child(node, "BASE_TO_USD_AGGREGATOR()"), answers, ratios)
        cap = _sdiv(base * int(p["getPriceCapRatio()"]), 10 ** int(p["RATIO_DECIMALS()"]))
        return min(asset, cap)
    if kind == "capo_ratio":
        base = price(_child(node, "BASE_TO_USD_AGGREGATOR()"), answers, ratios)
        r = (ratios or {}).get(node["address"], p["getRatio()"])
        return _sdiv(base * int(r), 10 ** int(p["RATIO_DECIMALS()"]))
    if kind == "peg_to_base":
        a_node, b_node = _child(node, "ASSET_TO_PEG()"), _child(node, "PEG_TO_BASE()")
        a = price(a_node, answers, ratios)
        b = price(b_node, answers, ratios)
        if a <= 0 or b <= 0:
            return 0
        shift = _decimals(a_node) + _decimals(b_node) - _decimals(node)
        return _sdiv(a * b, 10**shift)
    if kind == "sky_conversion":
        # MKR (jan2026, nguồn 0x44bb…): SKY/USD × 24000 × (1e18 − phí)/1e18; selector không rõ tên
        sky = price(_child(node, "0x3179e7f0"), answers, ratios)
        return _sdiv(sky * int(p["0x14a8bd0d"]) * (10**18 - int(p["0x6b6f4a9d"])), 10**18)
    if kind == "fixed_or_unknown":
        return int(p["latestAnswer()"])
    raise ValueError(f"no event-price formula for kind {kind!r} ({node['address']})")


def price_cap(node: dict) -> int:
    """Cap của ``capo_stable``: ``getPriceCap()``, bản cũ không có getter -> storage slot 2."""
    p = node["probes"]
    cap = p.get("getPriceCap()", "revert")
    return int(p["storage[2]"] if cap == "revert" else cap)


def aggregators(node: dict) -> list[str]:
    """Mọi aggregator (sau proxy) trong cây, theo thứ tự gặp, không lặp."""
    out: list[str] = []
    if node["kind"] == "chainlink_proxy":
        out.append(node["aggregator"])
    for child in node["children"].values():
        out += [a for a in aggregators(child) if a not in out]
    return out


def kinds(node: dict) -> set[str]:
    return {node["kind"]}.union(*(kinds(c) for c in node["children"].values()))


def group(node: dict, ratio_continuous: bool = False) -> str:
    """Nhóm prereg §3b của một cây nguồn.

    D: có nút ``pendle`` hoặc ``capo_ratio`` với tỷ giá đổi theo block (``ratio_continuous``).
    E: giá cố định (không aggregator). C: có ``capo_ratio``. B: có ``peg_to_base``. A: còn lại
    (proxy trực tiếp, có thể qua ``capo_stable``).
    """
    k = kinds(node)
    if "pendle" in k or ("capo_ratio" in k and ratio_continuous):
        return "D"
    if not aggregators(node):
        return "E"
    if "capo_ratio" in k:
        return "C"
    if "peg_to_base" in k:
        return "B"
    return "A"


def formula(node: dict) -> str:
    """Công thức đọc được, vd ``min(USDC / USD, cap)`` hoặc ``ETH / USD × ratio(0xae7a…)/1e18``."""
    kind = node["kind"]
    p = node["probes"]
    if kind == "chainlink_proxy":
        return str(p.get("description()", node["aggregator"]))
    if kind == "capo_stable":
        return f"min({formula(_child(node, 'ASSET_TO_USD_AGGREGATOR()'))}, {price_cap(node)})"
    if kind == "capo_stable_base":
        a = formula(_child(node, "ASSET_TO_USD_AGGREGATOR()"))
        b = formula(_child(node, "BASE_TO_USD_AGGREGATOR()"))
        return f"min({a}, ({b}) × {p['getPriceCapRatio()']}/1e{p['RATIO_DECIMALS()']})"
    if kind == "capo_ratio":
        base = formula(_child(node, "BASE_TO_USD_AGGREGATOR()"))
        return f"({base}) × ratio({p['RATIO_PROVIDER()']})/1e{p['RATIO_DECIMALS()']}"
    if kind == "peg_to_base":
        a = formula(_child(node, "ASSET_TO_PEG()"))
        b = formula(_child(node, "PEG_TO_BASE()"))
        return f"({a}) × ({b})"
    if kind == "sky_conversion":
        fee = int(p["0x6b6f4a9d"]) / 1e18
        return f"({formula(_child(node, '0x3179e7f0'))}) × {p['0x14a8bd0d']} × (1 − {fee:g})"
    if kind == "pendle":
        return f"({formula(_child(node, 'ASSET_TO_USD_AGGREGATOR()'))}) × chiết khấu PT"
    return f"hằng {p.get('latestAnswer()')}"
