# Vendored Aave sources

Fetched 2026-10-11T15:46:41Z from the `main` branch of each repo.
GitHub commit API was rate-limited, so provenance is anchored by content hash.
Re-run the fetch and diff these hashes to detect upstream changes.

| file | sha256 | upstream |
|---|---|---|
| v4_LiquidationLogic.sol | `2b15538f71061a6e` | aave/aave-v4 src/spoke/libraries/LiquidationLogic.sol |
| v4_PercentageMath.sol | `7d7ef5ccf48ed48a` | aave/aave-v4 src/libraries/math/PercentageMath.sol |
| v4_WadRayMath.sol | `ac8b39d30dd358e9` | aave/aave-v4 src/libraries/math/WadRayMath.sol |
| v3_LiquidationLogic.sol | `5d344687e00ec2ce` | aave-dao/aave-v3-origin src/contracts/protocol/libraries/logic/LiquidationLogic.sol |
| v3_GenericLogic.sol | `4b18019505e4fbfa` | aave-dao/aave-v3-origin src/contracts/protocol/libraries/logic/GenericLogic.sol |

## Deployed V3 sources (authoritative for Ethereum mainnet)

The `main`-branch `v3_LiquidationLogic.sol` above is **not** what runs on mainnet: it uses
`percentMulFloor/DivFloor/MulCeil`, while the deployed library uses legacy half-up
`percentMul/percentDiv` in `_calculateAvailableCollateralToLiquidate`. Using `main` rounding
gives a 2-wei collateral mismatch against real `LiquidationCall` events. `engine/v3_rules.py`
follows the deployed code.

| file | sha256 | source |
|---|---|---|
| v3_deployed_LiquidationLogic.sol | `6c6a62a69ea40ad9` | Sourcify-verified library `0x8dc095f287dbebd9e15f75bb3dfbf18389bb8104`, solc 0.8.27, linked from pool implementation `0x8147b99df7672a21809c9093e6f6ce1a60f119bd` (EIP-1967 slot of V3 Core pool) |

`GenericLogic` and `TokenMath` were diffed against the deployed sources and are identical to
the vendored copies. Fetched 2026-10-12.

## V4 event definition (added 2026-10-12)

| file | sha256 | source |
|---|---|---|
| v4_ISpoke.sol | `c5ad0f57edfa767a` | aave/aave-v4 main, src/spoke/interfaces/ISpoke.sol (`LiquidationCall` L261-273) |
| v4_IHubBase.sol | `0fe4842c6956a166` | aave/aave-v4 main, src/hub/interfaces/IHubBase.sol (`PremiumDelta` L12-16) |

## V4 Gate 2 dependencies (added 2026-10-12)

Callees of `LiquidationLogic._calculateLiquidationAmounts` ported in `engine/v4_liquidation.py`.

| file | sha256 | source |
|---|---|---|
| v4_MathUtils.sol | `cee560651d66c64f` | aave/aave-v4 main, src/libraries/math/MathUtils.sol |
| v4_UserPositionUtils.sol | `0e9edb3eddcacd16` | aave/aave-v4 main, src/spoke/libraries/UserPositionUtils.sol (`calculatePremiumDelta` L54-81) |
| v4_SpokeUtils.sol | `4f0647263143fd3e` | aave/aave-v4 main, src/spoke/libraries/SpokeUtils.sol (`toValue`) |
| v4_Premium.sol | `1d11e20706342c29` | aave/aave-v4 main, src/hub/libraries/Premium.sol |
