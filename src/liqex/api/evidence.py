"""The evidence behind every number on a liquidation page, in a form a reader can check alone.

Pure functions: engine objects and already-read chain data in, JSON-ready dicts out. Nothing here
reads the chain, so all of it is tested offline.

Design rules, because "trust me" is not a explanation:

* Big integers (balances, prices, health factors in WAD) travel as **strings**. JavaScript numbers
  lose precision above 2**53, and the point of this module is that a reader can compare digits.
* Every input is paired with the exact call that reproduces it: contract, function, block.
* Nothing is hidden behind "derived": formulas are spelled out, inputs are listed, and the one input
  that a plain ``eth_call`` cannot read (the prices the transaction used) is named as such.
* External claims are quoted verbatim from pages that were fetched on ``SOURCES_CHECKED_ON``.
"""

from __future__ import annotations

from liqex.engine import v3_rules as v3
from liqex.engine.types import PositionState
from liqex.engine.v4_account import V4Position, account
from liqex.forensics.attribution import Explanation, replay_actual
from liqex.forensics.transfers import Transfer
from liqex.ingest.v3_liquidations import LiquidationEvent
from liqex.ingest.v3_position import Registry

ETHERSCAN = "https://etherscan.io"
USD8 = 1e8
SOURCES_CHECKED_ON = "2026-10-19"

SOURCES = [
    {
        "id": "aave-labs-blog",
        "title": "Aave Labs: Aave V4's New Liquidation Engine (11/12/2025)",
        "url": "https://aave.com/blog/aave-v4-liquidations",
        "side": "critique of the V3 close factor",
        "quotes": [
            "The fixed close factor means that borrowers are often over-liquidated.",
            "This target is set by governance for each Spoke and gives the protocol more control over how liquidations are handled.",
            "The lower the health factor, the higher the bonus.",
        ],
    },
    {
        "id": "aave-help",
        "title": "Aave Help: Health Factor & Liquidations",
        "url": "https://aave.com/help/borrowing/liquidations",
        "side": "the rule as written for V3",
        "quotes": [
            "Up to 50% of total debt can be liquidated when the health factor is above 0.95",
            "both the collateral and debt values are at least $2,000 each",
            "Up to 100% of debt can be liquidated when the health factor is 0.95 or below",
        ],
    },
    {
        "id": "chaoslabs-v4",
        "title": "Chaos Labs: Aave v4 New Features and Risk Parameter Analysis, section 1.2",
        "url": "https://governance.aave.com/t/aave-v4-new-features-and-risk-parameter-analysis/23443",
        "side": "trade-offs of the V4 design",
        "quotes": [
            "This design can prolong the unprofitability of liquidations when the health factor begins to drop below 1",
            "This combination can delay liquidations, particularly for small positions.",
            "This formula ensures that the position is not over-liquidated beyond what is necessary to restore target health factor.",
        ],
    },
]


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def link(kind: str, value: str) -> str:
    return f"{ETHERSCAN}/{kind}/{value}"


def cast_call(to: str, signature: str, args: list[str], block: int) -> str:
    """A ``cast call`` (Foundry) that reproduces one read at one block."""
    parts = ["cast", "call", to, f'"{signature}"', *args, "--block", str(block)]
    return " ".join(parts) + " --rpc-url $RPC_URL"


def usd(value: int) -> float:
    return value / USD8


def asset_link(address: str) -> str:
    return link("address", address)


# --------------------------------------------------------------------------
# 1. The ledger: every input of the health factor, with its source
# --------------------------------------------------------------------------


def ledger_view(
    pre: PositionState,
    registry: Registry,
    prices_prev: dict[str, int | None],
    block: int,
    pool: str,
    oracle: str,
    data_provider: str,
) -> dict:
    """One row per collateral or debt balance, then the sums and the health factor by hand.

    Where each number comes from (this mirrors ``ingest.v3_position.read_position``):

    * balances: ``scaledBalanceOf(user)`` on the aToken / variable debt token at ``block - 1``;
    * interest indices, thresholds: read at ``block`` (the timestamp interest accrued to);
    * prices: the ones the pool read *inside* the transaction, found in its call trace.
    """
    prev = block - 1
    rows: list[dict] = []
    weighted_total = 0
    for r in pre.reserves:
        info = registry[r.reserve_id]
        for role in ("collateral", "debt"):
            if role == "collateral" and not r.used_as_collateral:
                continue
            if role == "debt" and not r.is_borrowed:
                continue
            if role == "collateral":
                scaled, index = r.scaled_a_token_balance, r.normalized_income
                balance, value = v3.a_token_balance(r), v3.collateral_in_base(r)
                token, index_fn = info.a_token, "getReserveNormalizedIncome"
                rounding = "xuống"
                lt = v3.effective_liquidation_threshold(pre, r)
                weighted_total += value * lt
            else:
                scaled, index = r.scaled_variable_debt, r.normalized_debt
                balance, value = v3.variable_debt_balance(r), v3.debt_in_base(r)
                token, index_fn = info.variable_debt_token, "getReserveNormalizedVariableDebt"
                rounding = "lên"
                lt = None
            emode = (
                pre.emode.category_id != 0 and pre.emode.allows_collateral(r.reserve_id)
                if role == "collateral"
                else False
            )
            prev_price = prices_prev.get(r.asset.lower())
            rows.append(
                {
                    "symbol": r.symbol,
                    "asset": r.asset,
                    "asset_url": asset_link(r.asset),
                    "role": role,
                    "decimals": r.decimals,
                    "scaled": {
                        "raw": str(scaled),
                        "token": token,
                        "token_url": asset_link(token),
                        "block": prev,
                        "cmd": cast_call(
                            token, "scaledBalanceOf(address)(uint256)", [pre.user], prev
                        ),
                    },
                    "index": {
                        "raw": str(index),
                        "block": block,
                        "cmd": cast_call(pool, f"{index_fn}(address)(uint256)", [r.asset], block),
                    },
                    "balance": {
                        "raw": str(balance),
                        "amount": balance / r.asset_unit,
                        "rounding": rounding,
                    },
                    "price": {
                        "tx_raw": str(r.price),
                        "prev_raw": None if prev_price is None else str(prev_price),
                        "tx_usd": r.price / USD8,
                        "prev_usd": None if prev_price is None else prev_price / USD8,
                        "changed": None if prev_price is None else prev_price != r.price,
                        "prev_cmd": cast_call(
                            oracle, "getAssetPrice(address)(uint256)", [r.asset], prev
                        ),
                    },
                    "threshold": None
                    if lt is None
                    else {
                        "bps": lt,
                        "source": "emode" if emode else "reserve",
                        "cmd": cast_call(
                            data_provider,
                            "getReserveConfigurationData(address)(uint256,uint256,uint256,uint256,uint256,bool,bool,bool,bool,bool)",
                            [r.asset],
                            block,
                        ),
                    },
                    "value_usd": usd(value),
                    "weighted_usd": None if lt is None else value * lt / 10_000 / USD8,
                }
            )
    acct = v3.calculate_account_data(pre)
    return {
        "rows": rows,
        "totals": {
            "collateral_usd": usd(acct.total_collateral_base),
            "weighted_usd": weighted_total / 10_000 / USD8,
            "debt_usd": usd(acct.total_debt_base),
            "hf_raw": str(acct.health_factor),
            "hf": None if acct.health_factor >= 2**128 else acct.health_factor / 1e18,
        },
        "emode": pre.emode.category_id,
    }


# --------------------------------------------------------------------------
# 2. Raw numbers from the event and the token transfers in the same transaction
# --------------------------------------------------------------------------


def event_view(event: LiquidationEvent, pre: PositionState) -> dict:
    coll, debt = pre.reserve(event.collateral_asset), pre.reserve(event.debt_asset)
    return {
        "tx": event.tx_hash,
        "tx_url": link("tx", event.tx_hash),
        "block": event.block,
        "block_url": link("block", str(event.block)),
        "log_index": event.log_index,
        "user": event.user,
        "user_url": link("address", event.user),
        "liquidator": event.liquidator,
        "liquidator_url": link("address", event.liquidator),
        "pool": event.pool,
        "pool_url": link("address", event.pool),
        "debt_to_cover": {
            "raw": str(event.debt_to_cover),
            "symbol": debt.symbol,
            "decimals": debt.decimals,
        },
        "collateral_amount": {
            "raw": str(event.liquidated_collateral_amount),
            "symbol": coll.symbol,
            "decimals": coll.decimals,
        },
        "receive_a_token": event.receive_a_token,
    }


def _find(
    transfers: list[Transfer], token: str, *, sender: str | None, recipient: str | None, value: int
):
    """The transfer of ``token`` that matches the role; an exact amount wins over a near one."""
    candidates = [
        t
        for t in transfers
        if t.token == token
        and (sender is None or t.sender == sender)
        and (recipient is None or t.recipient == recipient)
    ]
    exact = [t for t in candidates if t.value == value]
    return (exact or candidates or [None])[0]


def transfers_view(
    transfers: list[Transfer],
    event: LiquidationEvent,
    protocol_fee: int,
    collateral_a_token: str,
    pre: PositionState,
) -> list[dict]:
    """What this tool says moved versus what the token contracts say moved, side by side."""
    coll, debt = pre.reserve(event.collateral_asset), pre.reserve(event.debt_asset)
    wanted = [
        (
            "debt_paid",
            f"Nợ {debt.symbol} người thanh lý trả vào giao thức",
            event.debt_asset,
            debt,
            event.debt_to_cover,
            {"sender": event.liquidator, "recipient": None},
        )
    ]
    if not event.receive_a_token:
        wanted.append(
            (
                "collateral_to_liquidator",
                f"Thế chấp {coll.symbol} người thanh lý nhận",
                event.collateral_asset,
                coll,
                event.liquidated_collateral_amount,
                {"sender": None, "recipient": event.liquidator},
            )
        )
    if protocol_fee:
        wanted.append(
            (
                "protocol_fee",
                f"Phí giao thức (aToken của {coll.symbol}) chuyển cho kho bạc",
                collateral_a_token,
                coll,
                protocol_fee,
                {"sender": event.user, "recipient": None},
            )
        )
    out = []
    for role, label, token, reserve, expected, who in wanted:
        t = _find(transfers, token, value=expected, **who)
        out.append(
            {
                "role": role,
                "label": label,
                "token": token,
                "token_url": asset_link(token),
                "decimals": reserve.decimals,
                "expected_raw": str(expected),
                "found": t is not None,
                "found_raw": None if t is None else str(t.value),
                "from": None if t is None else t.sender,
                "to": None if t is None else t.recipient,
                "equal": t is not None and t.value == expected,
            }
        )
    return out


# --------------------------------------------------------------------------
# 3. Self-check against the contract's own answer
# --------------------------------------------------------------------------


def selfcheck_view(
    chain_hf: int, engine_hf: int | None, block_prev: int, pool: str, user: str, reason: str = ""
) -> dict:
    cmd = cast_call(
        pool,
        "getUserAccountData(address)(uint256,uint256,uint256,uint256,uint256,uint256)",
        [user],
        block_prev,
    )
    if engine_hf is None:
        return {"available": False, "reason": reason, "block": block_prev, "cmd": cmd}
    return {
        "available": True,
        "block": block_prev,
        "chain_raw": str(chain_hf),
        "engine_raw": str(engine_hf),
        "equal": chain_hf == engine_hf,
        "cmd": cmd,
    }


# --------------------------------------------------------------------------
# 4. What the protocol's rules allowed
# --------------------------------------------------------------------------


def rule_view(pre: PositionState, event: LiquidationEvent, ex: Explanation) -> dict:
    """Minimum needed, what the rules allowed at most, and what the liquidator actually repaid."""
    coll, debt = pre.reserve(event.collateral_asset), pre.reserve(event.debt_asset)
    acct = v3.calculate_account_data(pre)
    max_debt, _capped = v3.max_liquidatable_debt(pre, coll, debt, acct)
    coll_base = v3.collateral_in_base(coll)
    debt_base = v3.debt_in_base(debt)
    checks = {
        "collateral_at_least_2000": coll_base >= v3.MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD,
        "debt_at_least_2000": debt_base >= v3.MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD,
        "hf_above_095": acct.health_factor > v3.CLOSE_FACTOR_HF_THRESHOLD,
    }
    half = all(checks.values())
    if half:
        reason = "half"
    elif not checks["hf_above_095"]:
        reason = "full_low_hf"
    elif not checks["collateral_at_least_2000"] or not checks["debt_at_least_2000"]:
        reason = "full_small"
    else:
        reason = "half"
    unit = debt.asset_unit
    actual = ex.waterfall.debt_repaid
    minimum = ex.excess.minimum
    return {
        "symbol": debt.symbol,
        "reachable": minimum.reachable,
        "minimum": minimum.debt_to_cover / unit if minimum.reachable else None,
        "actual": actual / unit,
        "max_allowed": max_debt / unit,
        "actual_share_of_max": actual / max_debt if max_debt else None,
        "regime": "50%" if half else "100%",
        "reason": reason,
        "inputs": {
            "reserve_collateral_usd": usd(coll_base),
            "reserve_debt_usd": usd(debt_base),
            "total_debt_usd": usd(acct.total_debt_base),
            "hf": acct.health_factor / 1e18,
            **checks,
        },
    }


# --------------------------------------------------------------------------
# 5. Who gains and who loses
# --------------------------------------------------------------------------


def gas_view(
    gas_used: int | None, gas_price: int | None, eth_price_raw: int | None, events_in_tx: int
) -> dict:
    if gas_used is None or gas_price is None or eth_price_raw is None:
        return {"available": False}
    cost_eth = gas_used * gas_price / 1e18
    return {
        "available": True,
        "gas_used": gas_used,
        "gas_price_gwei": gas_price / 1e9,
        "cost_eth": cost_eth,
        "eth_price_usd": eth_price_raw / USD8,
        "cost_usd": cost_eth * eth_price_raw / USD8,
        "events_in_tx": events_in_tx,
    }


def parties_view(pre: PositionState, event: LiquidationEvent, ex: Explanation, gas: dict) -> dict:
    w, x = ex.waterfall, ex.excess
    acct = v3.calculate_account_data(pre)
    outcome = replay_actual(pre, event)
    liquidator_bonus = usd(w.liquidator_bonus_base)
    # Gas is a cost of the whole transaction. Netting it against one liquidation is only honest
    # when the transaction contains exactly that one liquidation.
    net = None
    if gas.get("available") and gas["events_in_tx"] == 1:
        net = liquidator_bonus - gas["cost_usd"]
    return {
        "borrower": {
            "debt_removed_usd": usd(w.collateral_seized_base - w.bonus_base),
            "collateral_lost_usd": usd(w.collateral_seized_base),
            "bonus_lost_usd": usd(w.bonus_base),
            "excess_bonus_usd": usd(x.excess_bonus_base) if x.minimum.reachable else None,
            "hf_before": ex.health_factor_before / 1e18,
            "hf_after": None if x.actual_hf_after >= 2**128 else x.actual_hf_after / 1e18,
        },
        "liquidator": {
            "gross_bonus_usd": liquidator_bonus,
            "gas": gas,
            "net_after_gas_usd": net,
            "note": "Chưa tính khoản trả cho người xây dựng khối (builder), phí vay chớp nhoáng (flash loan) nếu có, chi phí vốn hay rủi ro giá, nên đây là mức tối đa, không phải lợi nhuận ròng.",
        },
        "protocol": {
            "fee_usd": usd(w.protocol_fee_base),
            "collateral_ratio": acct.total_collateral_base / acct.total_debt_base
            if acct.total_debt_base
            else None,
            "bad_debt": v3.leaves_no_collateral(pre, outcome),
        },
    }


# --------------------------------------------------------------------------
# 5b. A live Aave V4 wallet: the spoke's own numbers next to ours
# --------------------------------------------------------------------------


def v4_position_evidence(pos: V4Position, spoke_address: str, oracle_address: str) -> dict:
    """Raw numbers (as strings) that a reader can compare with the spoke and re-read with ``cast``."""
    local = account(pos)
    chain = pos.chain
    compare = None
    if chain is not None:
        compare = [
            {
                "label": "Hệ số an toàn (đơn vị 1e18)",
                "decimals": 18,
                "chain_raw": str(chain.health_factor),
                "local_raw": str(local.health_factor),
                "equal": chain.health_factor == local.health_factor,
            },
            {
                "label": "Tổng nợ (giá trị × 1e27)",
                "decimals": 53,
                "chain_raw": str(chain.debt_value_ray),
                "local_raw": str(local.debt_value_ray),
                "equal": chain.debt_value_ray == local.debt_value_ray,
            },
            {
                "label": "Tổng thế chấp tính vào hệ số (giá trị, 1e26 = 1 USD)",
                "decimals": 26,
                "chain_raw": str(chain.collateral_value),
                "local_raw": str(local.collateral_value),
                "equal": chain.collateral_value == local.collateral_value,
            },
        ]
    block = pos.block
    commands = [
        {
            "id": "account",
            "label": f"Số do chính spoke {pos.spoke} báo, khối {block:,}",
            "why": "Kết quả gồm 7 số; số thứ 3 là hệ số an toàn (1e18), số thứ 4 là tổng thế chấp, số thứ 5 là tổng nợ (giá trị × 1e27).",
            "cmd": cast_call(
                spoke_address,
                "getUserAccountData(address)(uint256,uint256,uint256,uint256,uint256,uint256,uint256)",
                [pos.user],
                block,
            ),
        }
    ]
    holdings = []
    for h in pos.holdings:
        if not (
            (h.is_collateral and h.collateral_assets > 0) or (h.is_borrowing and h.debt_ray() > 0)
        ):
            continue
        holdings.append(
            {
                "reserve_id": h.reserve_id,
                "symbol": h.symbol,
                "decimals": h.decimals,
                "supplied_shares": str(h.supplied_shares),
                "drawn_shares": str(h.drawn_shares),
                "premium_shares": str(h.premium_shares),
                "price_raw": str(h.price),
                "collateral_factor_bps": h.collateral_factor,
            }
        )
        commands.append(
            {
                "id": f"position-{h.reserve_id}",
                "label": f"Cổ phần của {h.symbol} (reserve {h.reserve_id})",
                "why": "Kết quả: nợ gốc (drawn shares), premium shares, premium offset, cổ phần gửi vào (supplied shares), khóa cấu hình. Khớp các cột của bảng.",
                "cmd": cast_call(
                    spoke_address,
                    "getUserPosition(uint256,address)(uint120,uint120,int200,uint120,uint32)",
                    [str(h.reserve_id), pos.user],
                    block,
                ),
            }
        )
        commands.append(
            {
                "id": f"price-{h.reserve_id}",
                "label": f"Giá {h.symbol} do oracle của spoke trả",
                "why": "Giá với 8 chữ số thập phân.",
                "cmd": cast_call(
                    oracle_address, "getReservePrice(uint256)(uint256)", [str(h.reserve_id)], block
                ),
            }
        )
    return {
        "spoke_url": asset_link(spoke_address),
        "spoke_address": spoke_address,
        "oracle_url": asset_link(oracle_address),
        "block": block,
        "compare": compare,
        "holdings": holdings,
        "commands": commands,
    }


# --------------------------------------------------------------------------
# 6. Commands and limits
# --------------------------------------------------------------------------


def commands_view(event: LiquidationEvent, pool: str, trace_oracle: str, prev: int) -> list[dict]:
    return [
        {
            "id": "hf",
            "label": f"Hệ số an toàn do chính Aave báo, cuối khối {prev:,}",
            "why": "So với phần Tự đối chiếu. Giá trị thứ 6 trong kết quả là hệ số an toàn (đơn vị 1e18).",
            "cmd": cast_call(
                pool,
                "getUserAccountData(address)(uint256,uint256,uint256,uint256,uint256,uint256)",
                [event.user],
                prev,
            ),
        },
        {
            "id": "receipt",
            "label": "Toàn bộ nhật ký (log) của giao dịch",
            "why": "Tìm sự kiện LiquidationCall và các lệnh Transfer; so với phần Số liệu gốc.",
            "cmd": f"cast receipt {event.tx_hash} --rpc-url $RPC_URL",
        },
        {
            "id": "trace",
            "label": "Các giá oracle mà giao dịch thực sự đọc",
            "why": f"Đây là dữ liệu duy nhất không đọc được bằng eth_call thường. Trong kết quả, tìm các lời gọi tới oracle {trace_oracle} với hàm getAssetPrice(address): output là giá, 8 chữ số thập phân. Cần nút RPC hỗ trợ debug_traceTransaction.",
            "cmd": f'cast rpc debug_traceTransaction {event.tx_hash} \'{{"tracer":"callTracer"}}\' --rpc-url $RPC_URL',
        },
    ]


def limits_view(
    ledger: dict, selfcheck: dict, rule: dict, transfers: list[dict], event: LiquidationEvent
) -> list[str]:
    out = [
        "Giá lúc giao dịch lấy từ call trace của giao dịch. Trace chỉ do nút RPC có tính năng debug cung cấp; bạn có thể tự lấy bằng lệnh ở trên.",
        "Hệ số an toàn lúc giao dịch là kết quả tính toán, không phải con số có sẵn trên chain: Aave không lưu nó. Cách duy nhất để có là tính lại từ các số đầu vào trong sổ cái.",
        "“Mức tối thiểu” giả định mục tiêu là đưa hệ số về đúng 1,0. Với mục tiêu cao hơn, lượng nợ cần trả sẽ lớn hơn; Aave V4 chủ ý nhắm cao hơn 1,0.",
        "“Phần thưởng thừa” phụ thuộc vào định nghĩa mức tối thiểu ở trên; nó không có nghĩa là người thanh lý làm sai luật.",
    ]
    if rule["regime"] == "100%":
        out.append(
            "Ở mức hệ số này luật cho phép thanh lý toàn bộ khoản nợ, nên “mức tối đa luật cho phép” trùng với toàn bộ khoản nợ của tài sản đó."
        )
    if ledger.get("emode"):
        out.append(
            f"Ví đang bật chế độ eMode {ledger['emode']}: ngưỡng thanh lý và thưởng của danh mục eMode được áp dụng cho các tài sản thuộc danh mục."
        )
    if not selfcheck.get("available"):
        out.append(
            "Không tự đối chiếu được hệ số cuối khối trước với hợp đồng cho vụ này: "
            + (selfcheck.get("reason") or "không rõ lý do")
            + "."
        )
    elif not selfcheck.get("equal"):
        out.append(
            "Hệ số công cụ tự tính cuối khối trước KHÔNG trùng số hợp đồng báo: đừng dựa vào các kết luận bên dưới cho vụ này."
        )
    for t in transfers:
        if not t["equal"]:
            out.append(
                f"Lệnh chuyển token “{t['label']}” không khớp số công cụ tính: xem phần Số liệu gốc."
            )
    if event.receive_a_token:
        out.append(
            "Người thanh lý nhận thế chấp dưới dạng aToken, nên không có lệnh chuyển token gốc để đối chiếu."
        )
    return out


# --------------------------------------------------------------------------
# Everything together
# --------------------------------------------------------------------------


def build_evidence(
    *,
    event: LiquidationEvent,
    pre: PositionState,
    ex: Explanation,
    registry: Registry,
    prices_prev: dict[str, int | None],
    chain_hf: int,
    engine_hf_prev: int | None,
    selfcheck_reason: str,
    transfers: list[Transfer],
    gas_used: int | None,
    gas_price: int | None,
    eth_price_raw: int | None,
    events_in_tx: int,
    pool: str,
    oracle: str,
    data_provider: str,
) -> dict:
    prev = event.block - 1
    a_token = next((r.a_token for r in registry.values() if r.asset == event.collateral_asset), "")
    ledger = ledger_view(pre, registry, prices_prev, event.block, pool, oracle, data_provider)
    selfcheck = selfcheck_view(chain_hf, engine_hf_prev, prev, pool, event.user, selfcheck_reason)
    rule = rule_view(pre, event, ex)
    moved = transfers_view(transfers, event, ex.waterfall.protocol_fee, a_token, pre)
    gas = gas_view(gas_used, gas_price, eth_price_raw, events_in_tx)
    changed = [r["symbol"] for r in ledger["rows"] if r["price"]["changed"]]
    return {
        "block_before": prev,
        "event": event_view(event, pre),
        "transfers": moved,
        "ledger": ledger,
        "selfcheck": selfcheck,
        "prices": {
            "changed_symbols": sorted(set(changed)),
            "any_changed": bool(changed),
            "oracle": oracle,
            "oracle_url": asset_link(oracle),
        },
        "rule": rule,
        "parties": parties_view(pre, event, ex, gas),
        "commands": commands_view(event, pool, oracle, prev),
        "limits": limits_view(ledger, selfcheck, rule, moved, event),
        "sources": {"checked_on": SOURCES_CHECKED_ON, "items": SOURCES},
    }
