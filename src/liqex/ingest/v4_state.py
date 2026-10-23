"""Read the on-chain inputs of a V4 liquidation at block N-1 (pre-state of the tx's block).

Everything is an ``eth_call`` on the spoke / hub / oracle, so it is cached permanently by
``ArchiveRpc``. Known approximations (reported by the Gate 2 replay, not hidden):

* View calls at N-1 see the timestamp of N-1; the liquidation executes at the timestamp of N,
  so drawn index / hub share price are slightly stale unless ``timestamp_adjust`` is used.
* Same-block oracle or position changes that precede the liquidation inside block N are not
  visible at N-1.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.chain.abi import decode_result, encode_call
from liqex.chain.rpc import ArchiveRpc
from liqex.engine.math import RAY, bps_to_wad, mul_div_down
from liqex.engine.v4_liquidation import HubPreview, V4LiquidationInputs, to_value
from liqex.engine.v4_rules import V4LiquidationConfig
from liqex.ingest.v4_liquidations import V4LiquidationEvent

_ACCOUNT = "getUserAccountData(address)"
_POSITION = "getUserPosition(uint256,address)"
_RESERVE = "getReserve(uint256)"
_DYN = "getDynamicReserveConfig(uint256,uint32)"
_LIQ_CFG = "getLiquidationConfig()"
_ORACLE = "ORACLE()"
_PRICE = "getReservePrice(uint256)"
_DRAWN_INDEX = "getAssetDrawnIndex(uint256)"
_ADD_BY_ASSETS = "previewAddByAssets(uint256,uint256)"
_ADD_BY_SHARES = "previewAddByShares(uint256,uint256)"
_REMOVE_BY_SHARES = "previewRemoveByShares(uint256,uint256)"

_RESERVE_TYPES = ["address", "address", "uint16", "uint8", "uint24", "uint8", "uint32"]
_POSITION_TYPES = ["uint120", "uint120", "int200", "uint120", "uint32"]


@dataclass(frozen=True)
class ReplayState:
    inputs: V4LiquidationInputs
    hub: HubPreview
    account_health_factor: int


def _u(rpc, to: str, sig: str, args: tuple, block: int, types: list[str], ts: int | None = None):
    data = encode_call(sig, args)
    raw = rpc.call(to, data, block) if ts is None else rpc.call_at_time(to, data, block, ts)
    return decode_result(types, raw)


def _account_from_prices(
    rpc, spoke: str, user: str, block: int, ts: int | None, prices: dict[int, int]
) -> tuple[int, int]:
    """Recompute (healthFactor, totalDebtValueRay) with externally supplied prices."""
    count = _u(rpc, spoke, "getReserveCount()", (), block, ["uint256"])[0]
    avg_cf_sum = 0
    debt_value_ray = 0
    for rid in range(count):
        is_collateral, is_borrowing = _u(
            rpc,
            spoke,
            "getUserReserveStatus(uint256,address)",
            (rid, user),
            block,
            ["bool", "bool"],
        )
        if not (is_collateral or is_borrowing):
            continue
        _, hub, asset_id, dec, *_ = _u(rpc, spoke, _RESERVE, (rid,), block, _RESERVE_TYPES)
        drawn, prem_shares, prem_off, supplied, key = _u(
            rpc, spoke, _POSITION, (rid, user), block, _POSITION_TYPES
        )
        price = prices[rid]
        if is_collateral:
            cf = _u(rpc, spoke, _DYN, (rid, key), block, ["uint16", "uint32", "uint16"])[0]
            if cf > 0 and supplied > 0:
                amount = _u(
                    rpc, hub, _REMOVE_BY_SHARES, (asset_id, supplied), block, ["uint256"], ts
                )[0]
                avg_cf_sum += cf * to_value(amount, dec, price)
        if is_borrowing:
            index = _u(rpc, hub, _DRAWN_INDEX, (asset_id,), block, ["uint256"], ts)[0]
            debt_ray = drawn * index + (prem_shares * index - prem_off)
            debt_value_ray += to_value(debt_ray, dec, price)
    hf = mul_div_down(bps_to_wad(avg_cf_sum), RAY, debt_value_ray) if debt_value_ray else 2**256 - 1
    return hf, debt_value_ray


def read_replay_state(
    rpc: ArchiveRpc,
    ev: V4LiquidationEvent,
    block: int,
    debt_to_cover: int,
    timestamp: int | None = None,
    prices: dict[int, int] | None = None,
) -> ReplayState:
    """``prices`` (reserveId -> oracle price) replaces the oracle reads *and* forces the
    account data (HF, total debt) to be recomputed locally from them, mirroring
    ``Spoke._processUserAccountData`` (Spoke.sol L706-790). Needed when an oracle update
    earlier in the same block changed the prices the liquidation tx saw."""
    spoke = ev.spoke
    (_risk, _avg_cf, hf, _coll_value, debt_value_ray, _n_coll, _n_borrow) = _u(
        rpc, spoke, _ACCOUNT, (ev.user,), block, ["uint256"] * 7, timestamp
    )
    risk_premium = _risk
    if prices is not None:
        hf, debt_value_ray = _account_from_prices(rpc, spoke, ev.user, block, timestamp, prices)

    _, c_hub, c_asset, c_dec, *_ = _u(
        rpc, spoke, _RESERVE, (ev.collateral_reserve_id,), block, _RESERVE_TYPES
    )
    _, d_hub, d_asset, d_dec, *_ = _u(
        rpc, spoke, _RESERVE, (ev.debt_reserve_id,), block, _RESERVE_TYPES
    )

    c_pos = _u(rpc, spoke, _POSITION, (ev.collateral_reserve_id, ev.user), block, _POSITION_TYPES)
    d_pos = _u(rpc, spoke, _POSITION, (ev.debt_reserve_id, ev.user), block, _POSITION_TYPES)
    _c_drawn, _c_prem, _c_off, supplied_shares, c_key = c_pos
    drawn_shares, premium_shares, premium_offset, _d_supplied, _d_key = d_pos

    cf, max_bonus, fee = _u(
        rpc, spoke, _DYN, (ev.collateral_reserve_id, c_key), block, ["uint16", "uint32", "uint16"]
    )
    thf, hf_max, bonus_factor = _u(rpc, spoke, _LIQ_CFG, (), block, ["uint128", "uint64", "uint16"])
    oracle = _u(rpc, spoke, _ORACLE, (), block, ["address"])[0]
    if prices is not None:
        c_price, d_price = prices[ev.collateral_reserve_id], prices[ev.debt_reserve_id]
    else:
        c_price = _u(rpc, oracle, _PRICE, (ev.collateral_reserve_id,), block, ["uint256"])[0]
        d_price = _u(rpc, oracle, _PRICE, (ev.debt_reserve_id,), block, ["uint256"])[0]
    drawn_index = _u(rpc, d_hub, _DRAWN_INDEX, (d_asset,), block, ["uint256"], timestamp)[0]
    premium_debt_ray = premium_shares * drawn_index - premium_offset

    def _hub(sig: str):
        return lambda x: _u(rpc, c_hub, sig, (c_asset, x), block, ["uint256"], timestamp)[0]

    config = V4LiquidationConfig(
        target_health_factor=thf,
        health_factor_for_max_bonus=hf_max,
        liquidation_bonus_factor=bonus_factor,
        max_liquidation_bonus=max_bonus,
        collateral_factor=cf,
        liquidation_fee=fee,
        label=f"{spoke}/{ev.collateral_reserve_id}",
    )
    inputs = V4LiquidationInputs(
        health_factor=hf,
        total_debt_value_ray=debt_value_ray,
        supplied_shares=supplied_shares,
        drawn_shares=drawn_shares,
        premium_debt_ray=premium_debt_ray,
        drawn_index=drawn_index,
        collateral_decimals=c_dec,
        debt_decimals=d_dec,
        collateral_price=c_price,
        debt_price=d_price,
        config=config,
        debt_to_cover=debt_to_cover,
        premium_shares=premium_shares,
        premium_offset_ray=premium_offset,
        risk_premium=risk_premium,
    )
    hub = HubPreview(
        add_by_assets=_hub(_ADD_BY_ASSETS),
        add_by_shares=_hub(_ADD_BY_SHARES),
        remove_by_shares=_hub(_REMOVE_BY_SHARES),
    )
    return ReplayState(inputs=inputs, hub=hub, account_health_factor=hf)


__all__ = ["ReplayState", "read_replay_state"]
