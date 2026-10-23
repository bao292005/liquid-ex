"""Mainnet addresses, transcribed from ``bgd-labs/aave-address-book``.

Source: ``src/AaveV3Ethereum.sol``, ``src/AaveV3EthereumLido.sol``,
``src/AaveV3EthereumEtherFi.sol``, ``src/AaveV4Ethereum.sol`` (fetched 2026-10-12).

V4's Hub/Spoke split means there is no single "the pool" to query. Liquidation
policy lives on the *spoke*: ``getLiquidationConfig()`` is spoke-wide, while
``getDynamicReserveConfig(reserveId, key)`` is per reserve. A position's outcome
therefore depends on which spoke it sits in, which is why the counterfactual has
to sweep spokes rather than assume one parameter set.
"""

from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------
# Assets
# --------------------------------------------------------------------------

WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
WBTC = "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
USDT = "0xdAC17F958D2ee523a2206206994597C13D831ec7"
DAI = "0x6B175474E89094C44Da98b954EedeAC495271d0F"
WSTETH = "0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0"
GHO = "0x40D16FC0246aD3160Ccc09B8D0D3A2cD28aE6C2f"

# --------------------------------------------------------------------------
# Aave V3
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class V3Market:
    name: str
    pool: str
    oracle: str
    protocol_data_provider: str = ""


V3_CORE = V3Market(
    name="Core",
    pool="0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2",
    oracle="0x54586bE62E3c3580375aE3723C145253060Ca0C2",
    protocol_data_provider="0x497a1994c46d4f6C864904A9f1fac6328Cb7C8a6",
)

V3_PRIME = V3Market(
    name="Prime",
    pool="0x4e033931ad43597d96D6bcc25c280717730B58B1",
    oracle="0xE3C061981870C0C7b1f3C4F4bB36B95f1F260BE6",
)

V3_ETHERFI = V3Market(
    name="EtherFi",
    pool="0x0AA97c284e98396202b6A04024F5E2c65026F3c0",
    oracle="0x43b64f28A678944E0655404B0B98E443851cC34F",
)

V3_MARKETS = (V3_CORE, V3_PRIME, V3_ETHERFI)

LIQUIDATION_CALL_V3_SIG = "LiquidationCall(address,address,address,uint256,uint256,address,bool)"
LIQUIDATION_CALL_V3_TOPIC = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"

# --------------------------------------------------------------------------
# Aave V4
# --------------------------------------------------------------------------

V4_ACCESS_MANAGER = "0x08aE3BE30958cDd1847ec58fFfd4C451a87fDF01"
V4_HUB_CONFIGURATOR = "0x1F0753480bB03EaA00863224602267B7E0525C3d"
V4_SPOKE_CONFIGURATOR = "0x9BFFf48BFb5A7AE70c348d4d4cb97E8DEFa5389a"
V4_TREASURY_SPOKE = "0xB9B0b8616f6Bf6841972a52058132BE08d723155"

V4_HUBS = {
    "Core": "0xCca852Bc40e560adC3b1Cc58CA5b55638ce826c9",
    "Plus": "0x06002e9c4412CB7814a791eA3666D905871E536A",
    "Prime": "0x943827DCA022D0F354a8a8c332dA1e5Eb9f9F931",
    "GlobalDollar": "0x62d63197660c080236193CA60b70E49A08E90368",
}


@dataclass(frozen=True)
class V4Spoke:
    name: str
    spoke: str
    oracle: str


V4_SPOKES = (
    V4Spoke(
        "BlueChip",
        "0x973a023A77420ba610f06b3858aD991Df6d85A08",
        "0xdA1266a7b8620819dAE3F8bd6B546Da36e505bB8",
    ),
    V4Spoke(
        "Main",
        "0x94e7A5dCbE816e498b89aB752661904E2F56c485",
        "0x99B2B6CEa9C3D2fd8F4d90f86741C44B212a6127",
    ),
    V4Spoke(
        "EthenaCorrelated",
        "0x58131E79531caB1d52301228d1f7b842F26B9649",
        "0x9b91a0943CADf554742E8Fb358B1cC4ae4F85F01",
    ),
    V4Spoke(
        "EthenaEcosystem",
        "0xba1B3D55D249692b669A164024A838309B7508AF",
        "0xc390dbe9fc00D6db73C52d375642b47008C33c90",
    ),
    V4Spoke(
        "Forex",
        "0xD8B93635b8C6d0fF98CbE90b5988E3F2d1Cd9da1",
        "0xB3CE6E7b6d389a66eA4a3777bA07219d00FB3a9D",
    ),
    V4Spoke(
        "Gold",
        "0x65407b940966954b23dfA3caA5C0702bB42984DC",
        "0x0083421fd178749af2201ddA5A7C3feB5790B80c",
    ),
    V4Spoke(
        "PaxgGold",
        "0xAD75cE6354f87F3135cE10621d385d8D1e2562C2",
        "0x8CEcC12b23ED45EC2A9b9EB57EA6974c0cae850B",
    ),
    V4Spoke(
        "LombardBtc",
        "0x7EC68b5695e803e98a21a9A05d744F28b0a7753D",
        "0x198Cac7f54FFc7d709Ac0FEc4B6454CE73e21D3D",
    ),
    V4Spoke(
        "UsdgPendle",
        "0x956d8e0A89cfa3744428C4641b5a53B56167a7f9",
        "0x692cD2F7653680aFf316Ac309ce825FCF573B7Ee",
    ),
    V4Spoke(
        "EtherFiE",
        "0xbF10BDfE177dE0336aFD7fcCF80A904E15386219",
        "0xd8B153FaAA8f2b1bC774916FEd333A4F3dE48792",
    ),
    V4Spoke(
        "KelpE",
        "0x3131FE68C4722e726fe6B2819ED68e514395B9a4",
        "0x37C316996C714Bf906743071e04E62220b3271ac",
    ),
    V4Spoke(
        "LidoE",
        "0xe1900480ac69f0B296841Cd01cC37546d92F35Cd",
        "0x664D73b6C3591333Fd79510f7ce9ef81228824F5",
    ),
    V4Spoke(
        "UsdgMapleE",
        "0x774b9655413c34809c1f1b16b654465A89EBE989",
        "0x47a7cC7Fd47aCed15087a8b6e0ACFddCD63C811A",
    ),
)

V4_SPOKES_BY_NAME = {s.name: s for s in V4_SPOKES}

V4_LIQUIDATION_CALL_SIG = (
    "LiquidationCall(uint256,uint256,address,address,bool,uint256,uint256,"
    "(int256,int256,uint256),uint256,uint256,uint256)"
)
"""``ISpoke.LiquidationCall`` (reference/v4_ISpoke.sol L261-273). The first three
parameters are indexed (collateralReserveId, debtReserveId, user); the rest are data:
liquidator, receiveShares, debtAmountRestored, drawnSharesLiquidated,
premiumDelta(sharesDelta, offsetRayDelta, restoredPremiumRay), collateralAmountRemoved,
collateralSharesLiquidated, collateralSharesToLiquidator. ``reserveId`` keys both legs, so a
reserveId->asset map per spoke is needed (see :mod:`liqex.ingest.v4_params`)."""
