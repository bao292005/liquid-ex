"""Rebuild an Aave V3 user position from chain state.

Two block arguments are kept apart on purpose:

* ``state_block`` - where *user-specific* state is read: the ``UserConfiguration``
  bitmap, eMode category, and scaled aToken / debt-token balances.
* ``env_block`` - where *market* state is read: reserve configuration, liquidity and
  borrow indices (extrapolated to that block's timestamp), and oracle prices.

For a plain Gate 1 check they are equal. For a forensic reconstruction of a
liquidation in block ``N`` they are ``N-1`` (the user's balances before anything in
``N`` ran) and ``N`` (the timestamp the transaction actually accrued interest at),
with prices replaced by those the transaction read (see :mod:`liqex.ingest.tx_trace`).

Cache note: a registry is read once and reused, because the id/token/symbol mapping
is static and rebuilding it costs ~3 calls per listed reserve.
"""

from __future__ import annotations

from dataclasses import dataclass

from liqex.chain.abi import decode_result, encode_call, to_checksum
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3Market
from liqex.engine.types import (
    NO_EMODE,
    AccountData,
    EModeCategory,
    PositionState,
    ReserveState,
)
from liqex.ingest.v4_params import read_erc20_metadata

_RESERVE_DATA_TYPES = [
    "uint256",  # configuration
    "uint128",  # liquidityIndex
    "uint128",  # currentLiquidityRate
    "uint128",  # variableBorrowIndex
    "uint128",  # currentVariableBorrowRate
    "uint128",  # currentStableBorrowRate
    "uint40",  # lastUpdateTimestamp
    "uint16",  # id
    "address",  # aTokenAddress
    "address",  # stableDebtTokenAddress
    "address",  # variableDebtTokenAddress
    "address",  # interestRateStrategyAddress
    "uint128",  # accruedToTreasury
    "uint128",  # unbacked
    "uint128",  # isolationModeTotalDebt
]


@dataclass(frozen=True)
class ReserveInfo:
    """Static identity of a listed reserve."""

    asset: str
    reserve_id: int
    symbol: str
    a_token: str
    variable_debt_token: str


Registry = dict[int, ReserveInfo]


def _call(rpc: ArchiveRpc, to: str, signature: str, args: tuple, types: list[str], block: int):
    return decode_result(types, rpc.call(to, encode_call(signature, args), block))


def read_reserve_registry(rpc: ArchiveRpc, market: V3Market, block: int) -> Registry:
    """``reserve_id -> ReserveInfo`` for every reserve listed at ``block``."""
    (assets,) = _call(rpc, market.pool, "getReservesList()", (), ["address[]"], block)
    registry: Registry = {}
    for asset in assets:
        asset = to_checksum(asset)
        data = _call(
            rpc, market.pool, "getReserveData(address)", (asset,), _RESERVE_DATA_TYPES, block
        )
        reserve_id, a_token, variable_debt_token = data[7], data[8], data[10]
        symbol, _ = read_erc20_metadata(rpc, asset, block)
        registry[reserve_id] = ReserveInfo(
            asset=asset,
            reserve_id=reserve_id,
            symbol=symbol,
            a_token=to_checksum(a_token),
            variable_debt_token=to_checksum(variable_debt_token),
        )
    return registry


def _user_flags(user_config: int, reserve_id: int) -> tuple[bool, bool]:
    """``(is_borrowing, is_using_as_collateral)``: bit ``2i`` and ``2i+1`` of the bitmap."""
    return bool(user_config >> (2 * reserve_id) & 1), bool(user_config >> (2 * reserve_id + 1) & 1)


def read_emode(rpc: ArchiveRpc, market: V3Market, user: str, block: int) -> EModeCategory:
    (category_id,) = _call(rpc, market.pool, "getUserEMode(address)", (user,), ["uint256"], block)
    if category_id == 0:
        return NO_EMODE
    ltv, threshold, bonus, price_source, label = _call(
        rpc,
        market.pool,
        "getEModeCategoryData(uint8)",
        (category_id,),
        ["(uint16,uint16,uint16,address,string)"],
        block,
    )[0]
    if int(price_source, 16):
        # A custom eMode price source would make `getAssetPrice` the wrong price.
        raise NotImplementedError(f"eMode {category_id} uses a custom price source {price_source}")
    (bitmap,) = _call(
        rpc,
        market.pool,
        "getEModeCategoryCollateralBitmap(uint8)",
        (category_id,),
        ["uint128"],
        block,
    )
    return EModeCategory(
        category_id=category_id,
        ltv=ltv,
        liquidation_threshold=threshold,
        liquidation_bonus=bonus,
        collateral_bitmap=bitmap,
        label=label,
    )


def read_position(
    rpc: ArchiveRpc,
    market: V3Market,
    registry: Registry,
    user: str,
    state_block: int,
    env_block: int | None = None,
    price_overrides: dict[str, int] | None = None,
) -> PositionState:
    """Assemble the user's :class:`PositionState`; see the module docstring for the blocks."""
    env_block = state_block if env_block is None else env_block
    overrides = {k.lower(): v for k, v in (price_overrides or {}).items()}
    user = to_checksum(user)

    (user_config,) = _call(
        rpc, market.pool, "getUserConfiguration(address)", (user,), ["uint256"], state_block
    )

    reserves: list[ReserveState] = []
    for reserve_id in sorted(registry):
        info = registry[reserve_id]
        borrowing, collateral = _user_flags(user_config, reserve_id)
        if not (borrowing or collateral):
            continue

        dp = market.protocol_data_provider
        decimals, ltv, threshold, bonus, *_ = _call(
            rpc,
            dp,
            "getReserveConfigurationData(address)",
            (info.asset,),
            ["uint256"] * 5 + ["bool"] * 5,
            env_block,
        )
        (protocol_fee,) = _call(
            rpc, dp, "getLiquidationProtocolFee(address)", (info.asset,), ["uint256"], env_block
        )
        (income,) = _call(
            rpc, market.pool, "getReserveNormalizedIncome(address)", (info.asset,),
            ["uint256"], env_block,
        )  # fmt: skip
        (debt_index,) = _call(
            rpc, market.pool, "getReserveNormalizedVariableDebt(address)", (info.asset,),
            ["uint256"], env_block,
        )  # fmt: skip

        price = overrides.get(info.asset.lower())
        if price is None:
            (price,) = _call(
                rpc, market.oracle, "getAssetPrice(address)", (info.asset,), ["uint256"], env_block
            )

        scaled_a = scaled_debt = 0
        if collateral:
            (scaled_a,) = _call(
                rpc, info.a_token, "scaledBalanceOf(address)", (user,), ["uint256"], state_block
            )
        if borrowing:
            (scaled_debt,) = _call(
                rpc, info.variable_debt_token, "scaledBalanceOf(address)", (user,),
                ["uint256"], state_block,
            )  # fmt: skip

        reserves.append(
            ReserveState(
                asset=info.asset,
                symbol=info.symbol,
                decimals=decimals,
                reserve_id=reserve_id,
                price=price,
                ltv=ltv,
                liquidation_threshold=threshold,
                liquidation_bonus=bonus,
                liquidation_protocol_fee=protocol_fee,
                normalized_income=income,
                normalized_debt=debt_index,
                scaled_a_token_balance=scaled_a,
                scaled_variable_debt=scaled_debt,
                used_as_collateral=collateral,
                is_borrowed=borrowing,
            )
        )

    return PositionState(
        user=user,
        block=env_block,
        market=market.name,
        reserves=tuple(reserves),
        emode=read_emode(rpc, market, user, state_block),
        timestamp=rpc.get_block_timestamp(env_block),
    )


def read_account_data(rpc: ArchiveRpc, market: V3Market, user: str, block: int) -> AccountData:
    """``pool.getUserAccountData`` - the on-chain value Gate 1 compares against."""
    collateral, debt, _available, threshold, ltv, health_factor = _call(
        rpc, market.pool, "getUserAccountData(address)", (to_checksum(user),),
        ["uint256"] * 6, block,
    )  # fmt: skip
    return AccountData(
        total_collateral_base=collateral,
        total_debt_base=debt,
        avg_ltv=ltv,
        avg_liquidation_threshold=threshold,
        health_factor=health_factor,
    )
