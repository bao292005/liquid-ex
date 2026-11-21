"""Bước 0 prereg v2 (§3b, §8): cây nguồn giá AaveOracle V3 Core tại block đầu/cuối mỗi cửa sổ.

Với mọi tài sản trong ``data/price_paths/{đợt}.json``: ``getSourceOfAsset`` -> gọi thử các hàm view
phổ biến để nhận diện loại nút (proxy Chainlink / CAPO tỷ giá / CAPO stable / tích hai feed / cố định),
đi đệ quy xuống feed thành phần. Ghi lại hàm nào trả gì (``probes``; ``"revert"`` = hàm không có).
Kiểm: giá tính lại từ cây tại block đầu = ``getAssetsPrices`` cùng block (≤ 1 đơn vị 1e-8).

    uv run python scripts/sim_oracle_sources.py [--scenario oct2025] [--limit 3] [--dry]

Ghi ``data/sim_oracle_sources.json`` (trừ khi ``--limit``/``--dry``). Mọi ``eth_call`` qua cache SQLite.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from liqex.chain.abi import decode_single, encode_call, to_checksum
from liqex.chain.rpc import RevertError
from liqex.ingest import price_path as pp
from liqex.sim import oracle_sources as os_

WINDOWS = {"oct2025": (23536461, 23557920), "jan2026": (24351128, 24394065)}
OUT = ROOT / "data" / "sim_oracle_sources.json"
ORACLE = pp.ORACLE

# hàm view -> kiểu trả về
T = {
    "aggregator()": "address", "latestAnswer()": "int256", "decimals()": "uint8",
    "description()": "string", "phaseId()": "uint16", "typeAndVersion()": "string",
    "BASE_TO_USD_AGGREGATOR()": "address", "ASSET_TO_USD_AGGREGATOR()": "address",
    "RATIO_PROVIDER()": "address", "getRatio()": "int256", "RATIO_DECIMALS()": "uint8",
    "isCapped()": "bool", "getPriceCap()": "int256", "MATURITY()": "uint256",
    "discountRatePerYear()": "uint256", "ASSET_TO_PEG()": "address", "PEG_TO_BASE()": "address",
    "DECIMALS()": "uint8", "getPriceCapRatio()": "int256",
}  # fmt: skip
# selector không rõ tên (lấy từ bytecode nguồn MKR mới 0x44bb… ở jan2026), vai trò suy từ giá trị:
# feed SKY/USD, tỷ lệ 24000 SKY/MKR, phí 2e16 (= 2%); latestAnswer = feed × 24000 × (1 − 0.02) đúng từng đơn vị
T.update({"0x3179e7f0": "address", "0x14a8bd0d": "uint256", "0x6b6f4a9d": "uint256"})
ADDR_FNS = ("aggregator()", "0x3179e7f0", "BASE_TO_USD_AGGREGATOR()", "ASSET_TO_USD_AGGREGATOR()",
            "ASSET_TO_PEG()", "PEG_TO_BASE()")  # fmt: skip
CHILD_FNS = ADDR_FNS[1:]  # aggregator sau proxy không đi tiếp


def probe(rpc, addr: str, fn: str, block: int):
    """Giá trị trả về (address chữ thường / int / str / bool) hoặc ``"revert"``."""
    data = fn if fn.startswith("0x") else encode_call(fn)
    try:
        raw = rpc.call(addr, data, block)
    except RevertError:
        # hàm không có ở block đã chốt: lưu như "rỗng" để chạy lại không tốn request
        rpc.cache.put_call(block, addr, data, None)
        return "revert"
    if not raw:
        return "revert"
    v = decode_single(T[fn], raw)
    return v.lower() if T[fn] == "address" else v


def walk(rpc, addr: str, block: int, depth: int = 0) -> dict:
    """Nhận diện nút ``addr`` và đi đệ quy xuống feed thành phần."""
    addr = addr.lower()
    p: dict = {}

    def get(fn):
        if fn not in p:
            p[fn] = probe(rpc, addr, fn, block)
        return p[fn]

    node: dict = {"address": addr, "probes": p, "children": {}}
    if get("aggregator()") != "revert":
        node["kind"] = "chainlink_proxy"
        node["aggregator"] = p["aggregator()"]
        for fn in ("latestAnswer()", "decimals()", "description()", "phaseId()"):
            get(fn)
        node["aggregator_type"] = probe(rpc, node["aggregator"], "typeAndVersion()", block)
        return node
    for fn in ("latestAnswer()", "decimals()", "description()"):
        get(fn)
    if get("BASE_TO_USD_AGGREGATOR()") != "revert":
        node["kind"] = "capo_ratio"
        for fn in ("RATIO_PROVIDER()", "getRatio()", "RATIO_DECIMALS()", "isCapped()"):
            get(fn)
        if p["RATIO_PROVIDER()"] == "revert" and get("ASSET_TO_USD_AGGREGATOR()") != "revert":
            # vd EURC: min(EURC/USD, EUR/USD × getPriceCapRatio / 10^RATIO_DECIMALS)
            node["kind"] = "capo_stable_base"
            get("getPriceCapRatio()")
    elif get("ASSET_TO_USD_AGGREGATOR()") != "revert":
        node["kind"] = "capo_stable"
        for fn in ("getPriceCap()", "isCapped()", "MATURITY()"):
            get(fn)
        if p["MATURITY()"] != "revert":
            node["kind"] = "pendle"
            get("discountRatePerYear()")
        elif p["getPriceCap()"] == "revert":
            # bản cũ (vd USDe 0xc26d…): không có getter, cap ở storage slot 2 (kiểm bằng bytecode)
            v = rpc.request("eth_getStorageAt", [addr, hex(2), hex(block)])
            p["storage[2]"] = int(v, 16)
    elif get("ASSET_TO_PEG()") != "revert":
        node["kind"] = "peg_to_base"
        for fn in ("PEG_TO_BASE()", "DECIMALS()"):
            get(fn)
    elif get("0x3179e7f0") != "revert":
        node["kind"] = "sky_conversion"
        get("0x14a8bd0d")
        get("0x6b6f4a9d")
    else:
        node["kind"] = "fixed_or_unknown"
    if depth < 4:
        for fn in CHILD_FNS:
            if fn in p and p[fn] != "revert":
                node["children"][fn] = walk(rpc, p[fn], block, depth + 1)
    return node


def source_of(rpc, asset: str, block: int) -> str:
    raw = rpc.call(ORACLE, encode_call("getSourceOfAsset(address)", (to_checksum(asset),)), block)
    return decode_single("address", raw).lower()


def recheck(rpc, node: dict, block: int) -> tuple[dict, list[str]]:
    """Ở block cuối: đọc lại chỉ các hàm trả địa chỉ; đổi thì đi lại cả nhánh. -> (cây, thay đổi)."""
    for fn in ADDR_FNS:
        old = node["probes"].get(fn, "revert")
        if old != "revert" and probe(rpc, node["address"], fn, block) != old:
            return walk(rpc, node["address"], block), [f"{node['address']}.{fn}"]
    new = dict(node, children={})
    changes: list[str] = []
    for fn in ("getPriceCap()", "getPriceCapRatio()"):
        old = node["probes"].get(fn, "revert")
        if old != "revert" and (v := probe(rpc, node["address"], fn, block)) != old:
            changes.append(f"{node['address']}.{fn} {old} -> {v}")
    if "storage[2]" in node["probes"]:
        v = int(rpc.request("eth_getStorageAt", [node["address"], hex(2), hex(block)]), 16)
        if v != node["probes"]["storage[2]"]:
            changes.append(f"{node['address']}.storage[2] {node['probes']['storage[2]']} -> {v}")
    for fn, child in node["children"].items():
        new["children"][fn], ch = recheck(rpc, child, block)
        changes += ch
    return new, changes


def leaf_answers(node: dict, out: dict | None = None) -> dict:
    """aggregator -> latestAnswer() của proxy (đọc lúc dựng cây)."""
    out = {} if out is None else out
    if node["kind"] == "chainlink_proxy":
        out[node["aggregator"]] = int(node["probes"]["latestAnswer()"])
    for c in node["children"].values():
        leaf_answers(c, out)
    return out


def check(tree: dict, oracle_price: int) -> dict:
    """Giá tính lại từ cây (công thức module) so với AaveOracle cùng block."""
    try:
        px, err = os_.price(tree, leaf_answers(tree)), None
    except (ValueError, KeyError) as exc:
        px, err = None, str(exc)
    return {
        "oracle_price": str(oracle_price),
        "tree_price": None if px is None else str(px),
        "diff": None if px is None else px - oracle_price,
        "error": err,
    }


def capo_nodes(node: dict) -> list[dict]:
    own = [node] if node["kind"] == "capo_ratio" else []
    return own + [n for c in node["children"].values() for n in capo_nodes(c)]


def one_scenario(rpc, sc: str, limit: int | None, only=(), verbose=False) -> dict:
    path = pp.load(sc)
    assets = [x for x in path.assets if not only or path.assets[x].symbol in only][:limit]
    b0, b1 = WINDOWS[sc]
    # cùng calldata với đường v1 (điểm lưới đầu = b0) -> trúng cache
    oracle_px = dict(zip(path.assets, pp.read_prices(rpc, list(path.assets), b0)))
    out = {}
    px_end: dict = {}
    for asset in assets:
        src0 = source_of(rpc, asset, b0)
        tree = walk(rpc, src0, b0)
        # tỷ giá CAPO đổi sau đúng 1 block -> tăng liên tục (nhóm D)
        cont = {
            n["address"]: probe(rpc, n["address"], "getRatio()", b0 + 1) != n["probes"]["getRatio()"]
            for n in capo_nodes(tree)
        }
        src1 = source_of(rpc, asset, b1)
        check_end = None
        if src1 == src0:
            tree1, changes = recheck(rpc, tree, b1)
        else:
            tree1, changes = walk(rpc, src1, b1), [f"source {src0} -> {src1}"]
            if not px_end:
                px_end.update(zip(path.assets, pp.read_prices(rpc, list(path.assets), b1)))
            check_end = check(tree1, px_end[asset])
        aggs0, aggs1 = os_.aggregators(tree), os_.aggregators(tree1)
        out[asset] = {
            "symbol": path.assets[asset].symbol,
            "group": os_.group(tree, any(cont.values())),
            "formula": os_.formula(tree),
            "kinds": sorted(os_.kinds(tree)),
            "aggregators": aggs0 + [a for a in aggs1 if a not in aggs0],
            "aggregators_start": aggs0,
            "aggregators_end": aggs1,
            "changed_in_window": changes,
            "ratio_changes_next_block": cont,
            "check_start": check(tree, oracle_px[asset]),
            "group_end": os_.group(tree1, any(cont.values())) if changes else None,
            "formula_end": os_.formula(tree1) if changes else None,
            "check_end": check_end,
            "source_start": src0,
            "source_end": src1,
            "tree_start": tree,
            "tree_end": tree1 if changes else None,
        }
        c = out[asset]["check_start"]
        print(f"{sc} {out[asset]['symbol']:>10} {out[asset]['group']} diff={c['diff']} "
              f"{out[asset]['formula'][:70]} chg={changes} end={check_end}")  # fmt: skip
        if verbose and c["diff"] != 0:
            print("   ", c["error"], json.dumps(tree, default=str))
    return {"start": b0, "end": b1, "assets": out}


def _default_rpc():
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from liqex.chain.rpc import ArchiveRpc

    return ArchiveRpc()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=list(WINDOWS), action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", nargs="*", default=(), help="chỉ các ký hiệu này (không ghi file)")
    ap.add_argument("--verbose", action="store_true", help="in cây của tài sản không khớp giá")
    a = ap.parse_args(argv)
    rpc = _default_rpc()
    result = {"oracle": ORACLE, "scenarios": {}}
    for sc in a.scenario or list(WINDOWS):
        result["scenarios"][sc] = one_scenario(rpc, sc, a.limit, a.only, a.verbose)
    result["rpc_stats"] = dict(rpc.stats)
    print("rpc stats:", rpc.stats)
    if a.limit is None and not a.dry and not a.only and len(result["scenarios"]) == len(WINDOWS):
        OUT.write_text(json.dumps(result, indent=1, default=str))
        print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
