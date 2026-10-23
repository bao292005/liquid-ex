"""Read one wallet's whole Aave V4 position from chain, for any block.

Same getters the Gate 2 replay used (``ingest/v4_state``), so the account maths in
``engine/v4_account`` runs on inputs that were already proven wei-exact against real events.
Reads are plain ``eth_call`` at a concrete block and are cached by ``ArchiveRpc``.

A wallet with nothing supplied-as-collateral and nothing borrowed in a spoke is reported as
``None`` after a single call, so scanning all 13 spokes costs 13 calls for an inactive wallet.
"""

from __future__ import annotations

from liqex.chain.abi import decode_result, encode_call
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V4_SPOKES, V4Spoke
from liqex.engine.v4_account import V4Account, V4Holding, V4Position
from liqex.engine.v4_liquidation import HubPreview, to_value
from liqex.ingest.v4_params import read_erc20_metadata

_ACCOUNT_TYPES = ["uint256"] * 7
_RESERVE_TYPES = ["address", "address", "uint16", "uint8", "uint24", "uint8", "uint32"]
_POSITION_TYPES = ["uint120", "uint120", "int200", "uint120", "uint32"]
_DYN_TYPES = ["uint16", "uint32", "uint16"]
_LIQ_TYPES = ["uint128", "uint64", "uint16"]


def _call(rpc: ArchiveRpc, to: str, signature: str, args: tuple, types: list[str], block: int):
    return decode_result(types, rpc.call(to, encode_call(signature, args), block))


def read_chain_account(rpc: ArchiveRpc, spoke: V4Spoke, user: str, block: int) -> tuple[int, ...]:
    """``spoke.getUserAccountData`` as the raw 7-tuple (see :func:`read_v4_position`)."""
    return _call(rpc, spoke.spoke, "getUserAccountData(address)", (user,), _ACCOUNT_TYPES, block)


def read_v4_position(
    rpc: ArchiveRpc, spoke: V4Spoke, user: str, block: int, account: tuple[int, ...] | None = None
) -> V4Position | None:
    """The wallet's holdings in ``spoke`` at ``block``, or ``None`` if it has no position there."""
    risk, _avg_cf, chain_hf, chain_coll, chain_debt_ray, n_coll, n_borrow = (
        account if account is not None else read_chain_account(rpc, spoke, user, block)
    )
    if n_coll == 0 and n_borrow == 0:
        return None

    addr = spoke.spoke
    (count,) = _call(rpc, addr, "getReserveCount()", (), ["uint256"], block)
    holdings = []
    for rid in range(count):
        is_collateral, is_borrowing = _call(
            rpc, addr, "getUserReserveStatus(uint256,address)", (rid, user), ["bool", "bool"], block
        )
        if not (is_collateral or is_borrowing):
            continue
        underlying, hub, asset_id, decimals, *_ = _call(
            rpc, addr, "getReserve(uint256)", (rid,), _RESERVE_TYPES, block
        )
        drawn, prem_shares, prem_offset, supplied, key = _call(
            rpc, addr, "getUserPosition(uint256,address)", (rid, user), _POSITION_TYPES, block
        )
        cf, max_bonus, fee = _call(
            rpc, addr, "getDynamicReserveConfig(uint256,uint32)", (rid, key), _DYN_TYPES, block
        )
        (price,) = _call(rpc, spoke.oracle, "getReservePrice(uint256)", (rid,), ["uint256"], block)
        (index,) = _call(rpc, hub, "getAssetDrawnIndex(uint256)", (asset_id,), ["uint256"], block)
        symbol, _ = read_erc20_metadata(rpc, underlying, block)

        def hub_view(sig: str, hub=hub, asset_id=asset_id):
            return lambda x: _call(rpc, hub, sig, (asset_id, x), ["uint256"], block)[0]

        preview = HubPreview(
            add_by_assets=hub_view("previewAddByAssets(uint256,uint256)"),
            add_by_shares=hub_view("previewAddByShares(uint256,uint256)"),
            remove_by_shares=hub_view("previewRemoveByShares(uint256,uint256)"),
        )
        holdings.append(
            V4Holding(
                reserve_id=rid,
                symbol=symbol,
                decimals=decimals,
                price=price,
                collateral_factor=cf if is_collateral else 0,
                max_liquidation_bonus=max_bonus,
                liquidation_fee=fee,
                is_collateral=bool(is_collateral),
                is_borrowing=bool(is_borrowing),
                supplied_shares=supplied,
                collateral_assets=preview.remove_by_shares(supplied) if supplied else 0,
                drawn_shares=drawn if is_borrowing else 0,
                premium_shares=prem_shares if is_borrowing else 0,
                premium_offset_ray=prem_offset if is_borrowing else 0,
                drawn_index=index,
                hub=preview,
            )
        )

    thf, hf_max, bonus_factor = _call(rpc, addr, "getLiquidationConfig()", (), _LIQ_TYPES, block)
    return V4Position(
        spoke=spoke.name,
        user=user,
        block=block,
        holdings=tuple(holdings),
        target_health_factor=thf,
        health_factor_for_max_bonus=hf_max,
        liquidation_bonus_factor=bonus_factor,
        risk_premium=risk,
        chain=V4Account(
            health_factor=chain_hf,
            debt_value_ray=chain_debt_ray,
            collateral_value=chain_coll,
            weighted_cf_sum=0,
        ),
    )


def read_v4_wallet(
    rpc: ArchiveRpc, user: str, block: int, spokes: tuple[V4Spoke, ...] = V4_SPOKES
) -> list[V4Position]:
    """Every spoke where ``user`` has a position at ``block``."""
    out = []
    for spoke in spokes:
        pos = read_v4_position(rpc, spoke, user, block)
        if pos is not None:
            out.append(pos)
    return out


__all__ = ["read_chain_account", "read_v4_position", "read_v4_wallet", "to_value"]
