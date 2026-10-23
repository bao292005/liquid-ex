"""Synthetic positions for testing the engine without network access.

Parameters mirror real Ethereum Core reserve settings so the numbers these tests
assert on are in a realistic range.
"""

from __future__ import annotations

from liqex.engine.math import RAY
from liqex.engine.types import EModeCategory, PositionState, ReserveState

USD = 10**8  # Aave base currency unit on Ethereum

WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
WBTC = "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"


def weth(
    *,
    price_usd: float = 2_000.0,
    amount: float = 10.0,
    liquidation_threshold: int = 8_250,
    ltv: int = 8_000,
    liquidation_bonus: int = 10_500,
    liquidation_protocol_fee: int = 1_000,
    index: int = RAY,
    as_collateral: bool = True,
) -> ReserveState:
    return ReserveState(
        asset=WETH,
        symbol="WETH",
        decimals=18,
        reserve_id=0,
        price=int(price_usd * USD),
        ltv=ltv,
        liquidation_threshold=liquidation_threshold,
        liquidation_bonus=liquidation_bonus,
        liquidation_protocol_fee=liquidation_protocol_fee,
        normalized_income=index,
        normalized_debt=index,
        scaled_a_token_balance=int(amount * 10**18),
        used_as_collateral=as_collateral,
    )


def usdc_debt(
    *,
    price_usd: float = 1.0,
    amount: float = 17_000.0,
    index: int = RAY,
) -> ReserveState:
    return ReserveState(
        asset=USDC,
        symbol="USDC",
        decimals=6,
        reserve_id=1,
        price=int(price_usd * USD),
        ltv=7_500,
        liquidation_threshold=7_800,
        liquidation_bonus=10_450,
        liquidation_protocol_fee=1_000,
        normalized_income=index,
        normalized_debt=index,
        scaled_variable_debt=int(amount * 10**6),
        is_borrowed=True,
    )


def position_of(*reserves: ReserveState, emode: EModeCategory | None = None) -> PositionState:
    """Wrap reserves into a position with fixed user/block so tests stay comparable."""
    return PositionState(
        user="0x" + "11" * 20,
        block=20_000_000,
        market="v3-core",
        reserves=reserves,
        emode=emode or EModeCategory(category_id=0),
    )


def simple_position(
    *,
    collateral_eth: float = 10.0,
    eth_price: float = 2_000.0,
    debt_usdc: float = 17_000.0,
    emode: EModeCategory | None = None,
    **weth_kwargs,
) -> PositionState:
    """One WETH collateral, one USDC debt. The base case for every rule test."""
    return position_of(
        weth(price_usd=eth_price, amount=collateral_eth, **weth_kwargs),
        usdc_debt(amount=debt_usdc),
        emode=emode,
    )
