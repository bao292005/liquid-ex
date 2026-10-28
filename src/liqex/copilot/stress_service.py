"""Stress test service (plan F3): a V4 position through the shape of a past crash, as a JSON-ready dict.

Pure functions; everything that touches the outside world comes in through ``deps`` (duck-typed, in
production :class:`liqex.copilot.tools.Deps`): ``get_rpc()``, ``read_wallet`` (``(rpc, address, block)``
-> positions), ``data_dir`` and ``price_path_dir`` (``None`` means ``data/price_paths``). The module does
not import ``copilot.tools`` so the tool can import it.

Nothing here judges "better" or "worse". Every run carries a ``label_kind``: ``derived`` for a wallet run
under the position's own rules, ``assumed`` for a hand-built sample position or a "what if it sat in
spoke X" run.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from liqex.api import service
from liqex.engine.math import RAY
from liqex.engine.stress import MISSING_WARN_PCT, StressRun, run_v4
from liqex.engine.stress import compare_spokes as engine_compare_spokes
from liqex.engine.v4_account import V4Holding, V4Position
from liqex.engine.v4_liquidation import HubPreview
from liqex.engine.v4_rules import LIDO_E_WSTETH, MAIN_WETH, V4LiquidationConfig
from liqex.ingest import price_path as pp

STRESS_MISSING_WARN_PCT = MISSING_WARN_PCT
SCENARIOS = tuple(pp.SCENARIOS)
PIN_BLOCK = 26_170_919
USD8 = 10**8
_ONE_TO_ONE = HubPreview(lambda x: x, lambda x: x, lambda x: x)

WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
USDC = "0xA0b86991c6218b36c1d19D4a2E9Eb0cE3606eB48"
WSTETH = "0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0"


class StressError(Exception):
    """A refusal with a stable code and a message that is safe to show."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# --------------------------------------------------------------------------
# Price path
# --------------------------------------------------------------------------


def load_path(scenario: str, deps: Any) -> pp.PricePath:
    if scenario not in SCENARIOS:
        raise StressError("bad_scenario", f"scenario must be one of: {', '.join(SCENARIOS)}.", 422)
    base = getattr(deps, "price_path_dir", None) or pp.PRICE_PATH_DIR
    file = pp.file_for(scenario, Path(base))
    if not file.exists():
        raise StressError(
            "price_path_missing",
            f"Chưa có đường giá cho kịch bản {scenario} ({file.name}): chạy scripts/build_price_paths.py trước.",
            503,
        )
    try:
        path = pp.load_file(file)
    except (OSError, ValueError, KeyError) as exc:
        raise StressError("price_path_corrupt", f"Không đọc được đường giá {file.name}.", 503) from exc
    if path.n_points == 0:
        raise StressError("price_path_empty", f"Đường giá {file.name} chưa có điểm nào.", 503)
    return path


# --------------------------------------------------------------------------
# Sample positions (hand-built, for the demand-test post; never a real wallet)
# --------------------------------------------------------------------------

SAMPLE_IDS = (
    "eth_usdc_hf12",
    "eth_usdc_hf15",
    "eth_usdc_hf20",
    "wsteth_weth_hf12",
)
"""Collateral/debt pair and the starting health factor, e.g. 10 ETH against USDC at HF 1.2."""


def _holding(rid: int, symbol: str, dec: int, price_usd: int, cfg: V4LiquidationConfig, **kw: Any) -> V4Holding:
    return V4Holding(
        reserve_id=rid, symbol=symbol, decimals=dec, price=price_usd * USD8,
        collateral_factor=kw.get("cf", 0), max_liquidation_bonus=cfg.max_liquidation_bonus,
        liquidation_fee=cfg.liquidation_fee if kw.get("cf") else 0,
        is_collateral=bool(kw.get("cf")), is_borrowing=not kw.get("cf"),
        supplied_shares=kw.get("supplied", 0), collateral_assets=kw.get("supplied", 0),
        drawn_shares=kw.get("drawn", 0), premium_shares=0, premium_offset_ray=0,
        drawn_index=RAY, hub=_ONE_TO_ONE,
    )  # fmt: skip


def sample_position(sample_id: str) -> tuple[V4Position, dict[int, str]]:
    """``(position, {reserve_id: underlying address})``; parameters are the pinned live spoke's."""
    if sample_id not in SAMPLE_IDS:
        raise StressError("bad_sample", f"sample must be one of: {', '.join(SAMPLE_IDS)}.", 422)
    hf = int(sample_id[-2:]) / 10
    if sample_id.startswith("eth_usdc"):
        cfg, spoke = MAIN_WETH, "Sample/Main"
        coll = _holding(0, "WETH", 18, 2_000, cfg, cf=cfg.collateral_factor, supplied=10 * 10**18)
        debt_usd = int(10 * 2_000 * cfg.collateral_factor / 10_000 / hf)
        debt = _holding(1, "USDC", 6, 1, cfg, drawn=debt_usd * 10**6)
        under = {0: WETH, 1: USDC}
    else:
        cfg, spoke = LIDO_E_WSTETH, "Sample/LidoE"
        coll = _holding(0, "wstETH", 18, 2_400, cfg, cf=cfg.collateral_factor, supplied=100 * 10**18)
        debt_eth = 100 * 2_400 * cfg.collateral_factor / 10_000 / hf / 2_000
        debt = _holding(1, "WETH", 18, 2_000, cfg, drawn=int(debt_eth * 10**18))
        under = {0: WSTETH, 1: WETH}
    pos = V4Position(
        spoke=spoke, user="0x" + "00" * 20, block=PIN_BLOCK, holdings=(coll, debt),
        target_health_factor=cfg.target_health_factor,
        health_factor_for_max_bonus=cfg.health_factor_for_max_bonus,
        liquidation_bonus_factor=cfg.liquidation_bonus_factor,
    )  # fmt: skip
    return pos, under


# --------------------------------------------------------------------------
# Reading a real wallet
# --------------------------------------------------------------------------


def _underlying_table(deps: Any) -> dict[tuple[str, int], str]:
    """``(spoke name, reserve_id) -> underlying`` from the stored V4 parameter snapshot."""
    file = Path(getattr(deps, "data_dir", service.DATA)) / "v4_params.json"
    try:
        payload = json.loads(file.read_text())
        return {(r["spoke"], int(r["reserve_id"])): r["underlying"] for s in payload["spokes"] for r in s["reserves"]}
    except (OSError, ValueError, KeyError) as exc:
        raise StressError("data_missing", "Thiếu data/v4_params.json để ánh xạ tài sản V4 sang đường giá.", 503) from exc


def _read_wallet(address: str, spoke: str | None, deps: Any) -> tuple[list[tuple[V4Position, dict[int, str]]], int]:
    rpc = deps.get_rpc()
    block = int(rpc.block_number())
    reader = getattr(deps, "read_wallet", None) or _default_reader()
    positions = service.limited(reader)(rpc, address, block)
    if spoke is not None:
        positions = [p for p in positions if p.spoke == spoke]
    if not positions:
        raise StressError("no_position", "Ví không có vị thế Aave V4 (ở thị trường con đã chọn) tại block hiện tại.", 404)
    bad = [p.spoke for p in positions if not service.is_verified(p)]
    if bad:
        raise StressError("unverified", "Số của engine lệch với số của chính thị trường con, nên không dùng: " + ", ".join(bad) + ".", 422)
    table = _underlying_table(deps)
    return [(p, {h.reserve_id: table[(p.spoke, h.reserve_id)] for h in p.holdings if (p.spoke, h.reserve_id) in table}) for p in positions], block


def _default_reader():
    from liqex.ingest.v4_position import read_v4_wallet

    return read_v4_wallet


# --------------------------------------------------------------------------
# View pieces
# --------------------------------------------------------------------------


def _run_dict(run: StressRun, label_kind: str) -> dict:
    return {
        "rules": run.rules,
        "spoke": run.spoke,
        "label_kind": label_kind,
        "flags": list(run.flags),
        "events": run.events,
        "hf_series": [[b, h] for b, h in run.hf_series],
        "totals": run.totals,
        "missing_value_pct": run.missing_value_pct,
        "stop_reasons": run.stop_reasons,
    }


def _position_usd(pos: V4Position) -> float:
    return sum(r["usd"] for r in service.funded_rows(pos))


def _path_summary(path: pp.PricePath, items: list[tuple[V4Position, Mapping[int, str]]]) -> dict:
    """Trough of each asset the position holds that has a path: ``m_t = P_t / P_t0`` (plan 5.1)."""
    blocks, assets, seen = path.blocks, [], set()
    for pos, under in items:
        for h in pos.holdings:
            addr = under.get(h.reserve_id)
            if not addr or addr in seen or not pp.has_path(path, addr):
                continue
            seen.add(addr)
            m = pp.ratios(path, addr)
            i = min(range(len(m)), key=m.__getitem__)
            assets.append(
                {
                    "symbol": path.asset(addr).symbol,
                    "address": addr,
                    "trough_change_pct": (m[i] - 1) * 100,
                    "trough_block": blocks[i],
                    "final_change_pct": (m[-1] - 1) * 100,
                }
            )
    return {"n_points": path.n_points, "complete": path.complete, "assets": assets}


def _scenario(path: pp.PricePath, items: list, runs: list[StressRun]) -> dict:
    covered, missing, weight, acc = [], [], 0.0, 0.0
    for (pos, under), run in zip(items, runs, strict=True):
        v = _position_usd(pos)
        weight, acc = weight + v, acc + v * run.missing_value_pct
        for h in pos.holdings:
            if h.collateral_assets <= 0 and h.debt_ray() <= 0:
                continue
            ok = bool(under.get(h.reserve_id)) and pp.has_path(path, under[h.reserve_id])
            (covered if ok else missing).append(h.symbol)
    return {
        "id": path.scenario,
        "start_block": path.start,
        "end_block": path.end,
        "step": path.step,
        "n_points": path.n_points,
        "assets_covered": sorted(set(covered)),
        "assets_missing": sorted(set(missing)),
        "missing_value_pct": acc / weight if weight else 0.0,
    }


def assumptions(sample: bool, compare: bool) -> list[str]:
    out = [
        "Người vay giữ nguyên vị thế, không phản ứng trong cả đợt sập.",
        "Không tính lãi trong cửa sổ.",
        "Thanh lý ở điểm lưới đầu tiên có HF dưới 1, theo giá cuối block; tối đa 20 lần thanh lý mỗi điểm.",
        "Liquidator lấy cặp tài sản lớn nhất, với số yêu cầu không giới hạn.",
        "Lặp lại hình dạng giá (tỉ lệ giá so với điểm đầu), không phải giá tuyệt đối; oracle V4 đi cùng tỉ lệ.",
        "Tài sản không có đường giá giữ nguyên giá: kết quả có thể lạc quan.",
        "Không tính cap cung/vay, thanh khoản, gas hay SVR.",
        "bonus_usd đã gồm phí giao thức; protocol_fee_usd là phần trong đó đi vào kho bạc, báo riêng.",
    ]
    if sample:
        out.append("Vị thế mẫu dựng tay (giá và số dư minh họa), không phải ví của ai; tham số lấy từ spoke ghim.")
    if compare:
        out.append(
            f"Cột 'nếu ở spoke X' là giả định: tham số ghim tại block {PIN_BLOCK:,} của cặp WETH/wstETH "
            "(mức thưởng tối đa, phí, target HF) áp cho mọi tài sản thế chấp của vị thế; hệ số thế chấp giữ của chính vị thế."
        )
    return out


LIMITS = (
    "Chỉ vị thế Aave V4; ví V3 chưa được hỗ trợ ở đây.",
    "Lưới giá thưa (khoảng 5 phút một điểm, giá cuối block): biến động trong một block hoặc giữa hai điểm không thấy.",
    "Debt có risk premium không được kiểm chứng với chain; engine chỉ gắn cờ.",
)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def stress_view(
    address: str | None = None,
    sample: str | None = None,
    scenario: str = "oct2025",
    *,
    spoke: str | None = None,
    compare_spokes: bool = False,
    deps: Any,
) -> dict:
    """Run the position through ``scenario``; the dict follows plan F3 (``/api/stress`` response)."""
    if (address is None) == (sample is None):
        raise StressError("bad_args", "Cần đúng một trong hai: address hoặc sample.", 422)
    path = load_path(scenario, deps)
    block: int | None = None
    if sample is not None:
        items = [sample_position(sample)]
        own_kind = "assumed"
    else:
        items, block = _read_wallet(address, spoke, deps)
        own_kind = "derived"
    runs = [run_v4(pos, path, underlying=under) for pos, under in items]
    scen = _scenario(path, items, runs)
    out_runs = [_run_dict(r, own_kind) for r in runs]
    if compare_spokes:
        pos, under = next(((p, u) for p, u in items if _has_debt(p)), items[0])
        out_runs += [_run_dict(r, "assumed") for r in engine_compare_spokes(pos, path, underlying=under)]
    return service.clean(
        {
            "address": address,
            "sample": sample,
            "block": block,
            "scenario": scen,
            "path_summary": _path_summary(path, items),
            "runs": out_runs,
            "assumptions": assumptions(sample is not None, compare_spokes),
            "limits": list(LIMITS) + ([] if path.complete else ["Đường giá chưa đủ điểm: chỉ chạy tới điểm cuối có giá."]),
            "warn_missing": scen["missing_value_pct"] > STRESS_MISSING_WARN_PCT,
        }
    )


def _has_debt(pos: V4Position) -> bool:
    return any(h.is_borrowing and h.debt_ray() > 0 for h in pos.holdings)
