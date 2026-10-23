"""Detect an oracle that disagrees with the asset's own exchange rate.

Aave prices yield-bearing assets (wstETH, weETH, ...) as ``exchange rate x base-asset price``,
with the rate capped by a CAPO adapter so a manipulated rate cannot inflate collateral. If the
cap lags the real rate the oracle *under*-prices the asset and healthy positions become
liquidatable. This happened to wstETH on 2026-03-10: the oracle implied 1.19395 stETH per wstETH
while the token's own ``getStETHByWstETH`` returned 1.22885 (-2.84%), for roughly 1,200 blocks.

Method: read the token's real rate, compare it with ``oracle(asset) / oracle(base)``, and flag a
deviation beyond :data:`TOLERANCE_BPS`. On mainnet the two agree to the last digit for all five
registered assets in normal times (checked at blocks 24.7M, 25.0M and 26.17M), so any deviation
this large is a real discrepancy, not noise.

Two assumptions to keep in mind:

* the base asset is treated as worth its own oracle price (stETH = ETH for wstETH, USDe for sUSDe);
  a base-asset depeg would show up as a deviation too, and is a different kind of event;
* the base price comes from the liquidation tx's own oracle reads when the position holds the base
  asset, otherwise from the oracle at the liquidation block.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from liqex.chain.abi import decode_single, encode_call
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3Market
from liqex.engine import v3_rules as v3
from liqex.engine.types import PositionState

TOLERANCE_BPS = 10
"""0.10%. Normal-time deviation is exactly zero; the March 2026 incident was 284 bps."""

WAD = 10**18
_WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
_USDE = "0x4c9EDD5852cd905f086C759E8383e09bff1E68B3"


@dataclass(frozen=True)
class YieldAsset:
    symbol: str
    token: str
    rate_signature: str
    rate_args: tuple
    base_asset: str


YIELD_ASSETS: tuple[YieldAsset, ...] = (
    YieldAsset(
        "wstETH",
        "0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0",
        "getStETHByWstETH(uint256)",
        (WAD,),
        _WETH,
    ),
    YieldAsset(
        "weETH",
        "0xCd5fE23C85820F7B72D0926FC9b05b43E359b7ee",
        "getEETHByWeETH(uint256)",
        (WAD,),
        _WETH,
    ),
    YieldAsset("cbETH", "0xBe9895146f7AF43049ca1c1AE358B0541Ea49704", "exchangeRate()", (), _WETH),
    YieldAsset(
        "rETH", "0xae78736Cd615f374D3085123A210448E74Fc6393", "getExchangeRate()", (), _WETH
    ),
    YieldAsset(
        "sUSDe",
        "0x9D39A5DE30e57443BfF2A8307A4256c8797A3497",
        "convertToAssets(uint256)",
        (WAD,),
        _USDE,
    ),
)
_BY_ADDRESS = {a.token.lower(): a for a in YIELD_ASSETS}


@dataclass(frozen=True)
class OracleCheck:
    symbol: str
    oracle_ratio: int
    """``oracle(asset) / oracle(base)``, WAD."""
    true_ratio: int
    """The token's own exchange rate, WAD."""
    deviation_bps: int
    """Signed: negative means the oracle prices the asset *below* its real rate."""

    @property
    def anomalous(self) -> bool:
        return abs(self.deviation_bps) > TOLERANCE_BPS


def yield_asset(address: str) -> YieldAsset | None:
    return _BY_ADDRESS.get(address.lower())


def true_rate(rpc: ArchiveRpc, asset: YieldAsset, block: int) -> int:
    raw = rpc.call(asset.token, encode_call(asset.rate_signature, asset.rate_args), block)
    return decode_single("uint256", raw)


def oracle_price(rpc: ArchiveRpc, market: V3Market, asset: str, block: int) -> int:
    raw = rpc.call(market.oracle, encode_call("getAssetPrice(address)", (asset,)), block)
    return decode_single("uint256", raw)


def compare(asset: YieldAsset, price: int, base_price: int, rate: int) -> OracleCheck:
    """Pure comparison of one oracle reading against the token's real rate."""
    ratio = price * WAD // base_price
    return OracleCheck(asset.symbol, ratio, rate, (ratio - rate) * 10_000 // rate)


def check_at_block(rpc: ArchiveRpc, market: V3Market, asset: YieldAsset, block: int) -> OracleCheck:
    price = oracle_price(rpc, market, asset.token, block)
    base = oracle_price(rpc, market, asset.base_asset, block)
    return compare(asset, price, base, true_rate(rpc, asset, block))


@dataclass(frozen=True)
class PositionOracleReport:
    check: OracleCheck
    role: str
    """``"collateral"`` or ``"debt"``: which side of the position the asset sits on."""
    hf_as_priced: int
    hf_corrected: int
    """Health factor if the asset were priced at its real exchange rate."""

    @property
    def wrongful(self) -> bool:
        """Liquidatable at the oracle price but safe at the real rate."""
        return self.hf_as_priced < WAD <= self.hf_corrected


def check_position(
    rpc: ArchiveRpc, market: V3Market, position: PositionState
) -> list[PositionOracleReport]:
    """Check every registered yield-bearing asset the position holds.

    ``position`` is the one rebuilt from the liquidation tx, so its prices are what the pool read.
    """
    reports = []
    as_priced = v3.calculate_account_data(position).health_factor
    for reserve in position.reserves:
        asset = yield_asset(reserve.asset)
        if asset is None or not (reserve.used_as_collateral or reserve.is_borrowed):
            continue
        try:
            base_price = position.reserve(asset.base_asset).price
        except KeyError:
            base_price = oracle_price(rpc, market, asset.base_asset, position.block)
        rate = true_rate(rpc, asset, position.block)
        check = compare(asset, reserve.price, base_price, rate)
        corrected_price = base_price * rate // WAD
        fixed = replace(
            position,
            reserves=tuple(
                replace(r, price=corrected_price) if r.asset == reserve.asset else r
                for r in position.reserves
            ),
        )
        reports.append(
            PositionOracleReport(
                check=check,
                role="collateral" if reserve.used_as_collateral else "debt",
                hf_as_priced=as_priced,
                hf_corrected=v3.calculate_account_data(fixed).health_factor,
            )
        )
    return reports
