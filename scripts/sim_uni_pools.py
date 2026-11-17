"""Địa chỉ pool Uniswap v3 tính OFFLINE (CREATE2) cho 11 cặp §4 × 4 bậc phí + SQL BigQuery lấy event Swap.

Địa chỉ token lấy từ ``data/price_paths/oct2025.json`` (theo ký hiệu), không ghi tay. Tự kiểm: pool
WETH/USDC 0.05% phải là 0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640, sai thì dừng.

    uv run python scripts/sim_uni_pools.py

Ghi ``data/sim_uni_pools.json`` và ``data/sql/sim_uni_swaps.sql`` (KHÔNG chạy BigQuery).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from liqex.sim import uniswap as uni

PAIRS = (
    ("WETH", "USDC"), ("WETH", "USDT"), ("WBTC", "WETH"), ("cbBTC", "USDC"), ("wstETH", "WETH"),
    ("weETH", "WETH"), ("LINK", "WETH"), ("UNI", "WETH"), ("AAVE", "WETH"), ("CRV", "WETH"),
    ("BAL", "WETH"),
)  # fmt: skip
KNOWN = {("WETH", "USDC", 500): "0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640"}
# (nhãn, ngày đầu, ngày cuối, block đầu, block cuối) — §2 prereg
WINDOWS = (
    ("oct2025", "2025-10-08", "2025-10-16", 23536461, 23557920),
    ("jan2026", "2026-01-27", "2026-02-12", 24351128, 24394065),
)
PATH_FILE = ROOT / "data" / "price_paths" / "oct2025.json"
OUT_JSON = ROOT / "data" / "sim_uni_pools.json"
OUT_SQL = ROOT / "data" / "sql" / "sim_uni_swaps.sql"


def token_table(path_file: Path = PATH_FILE) -> dict[str, tuple[str, int]]:
    """ký hiệu -> (địa chỉ checksum, decimals) từ file đường giá."""
    assets = json.loads(path_file.read_text())["assets"]
    return {v["symbol"]: (addr, int(v["decimals"])) for addr, v in assets.items()}


def build_pools(tokens: dict[str, tuple[str, int]]) -> list[dict]:
    out = []
    for a, b in PAIRS:
        for fee in uni.FEE_TIERS:
            pool, t0, t1 = uni.pool_address(tokens[a][0], tokens[b][0], fee)
            sym = {tokens[a][0].lower(): a, tokens[b][0].lower(): b}
            dec = {tokens[a][0].lower(): tokens[a][1], tokens[b][0].lower(): tokens[b][1]}
            out.append({
                "pair": f"{a}/{b}", "fee": fee, "pool": pool,
                "token0": t0, "token1": t1,
                "symbol0": sym[t0.lower()], "symbol1": sym[t1.lower()],
                "decimals0": dec[t0.lower()], "decimals1": dec[t1.lower()],
            })  # fmt: skip
    return out


def self_check(pools: list[dict]) -> None:
    got = {(p["pair"], p["fee"]): p["pool"] for p in pools}
    for (a, b, fee), want in KNOWN.items():
        if got[(f"{a}/{b}", fee)] != want:
            raise SystemExit(f"TỰ KIỂM SAI: {a}/{b} {fee} = {got[(f'{a}/{b}', fee)]}, cần {want}")
    if len({p["pool"] for p in pools}) != len(pools):
        raise SystemExit("TỰ KIỂM SAI: có địa chỉ pool trùng")


def build_sql(pools: list[dict]) -> str:
    last = len(pools) - 1  # dấu phẩy phải đứng TRƯỚC chú thích "--"
    addrs = "\n".join(
        f"    '{p['pool'].lower()}'{',' if i < last else ''}  -- {p['pair']} {p['fee']}"
        for i, p in enumerate(pools)
    )
    wins = "\n    OR ".join(
        f"(block_timestamp >= TIMESTAMP('{d0}')"
        f" AND block_timestamp < TIMESTAMP_ADD(TIMESTAMP('{d1}'), INTERVAL 1 DAY)"
        f" AND block_number BETWEEN {b0} AND {b1})"
        for _, d0, d1, b0, b1 in WINDOWS
    )
    return (
        "-- Swap events của 44 pool Uniswap v3 (11 cặp × 4 bậc phí), 2 cửa sổ prereg §2/§4.\n"
        "-- Sinh bởi scripts/sim_uni_pools.py; chạy BigQuery do Jarvis. Giải mã data: liqex.sim.uniswap.decode_swap.\n"
        "SELECT address, block_number, log_index, data\n"
        "FROM `bigquery-public-data.crypto_ethereum.logs`\n"
        f"WHERE topics[SAFE_OFFSET(0)] = '{uni.SWAP_TOPIC0}'\n"
        f"  AND address IN (\n{addrs}\n  )\n"
        f"  AND (\n    {wins}\n  )\n"
        "ORDER BY block_number, log_index;\n"
    )


def main() -> int:
    pools = build_pools(token_table())
    self_check(pools)
    OUT_JSON.write_text(json.dumps({"factory": uni.FACTORY, "init_code_hash": uni.POOL_INIT_CODE_HASH,
                                    "pools": pools}, indent=1))  # fmt: skip
    OUT_SQL.parent.mkdir(parents=True, exist_ok=True)
    OUT_SQL.write_text(build_sql(pools))
    print(f"{len(pools)} pool; tự kiểm WETH/USDC 0.05% = {KNOWN[('WETH', 'USDC', 500)]}: KHỚP")
    print(f"Ghi {OUT_JSON} và {OUT_SQL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
