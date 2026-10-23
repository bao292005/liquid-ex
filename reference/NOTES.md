# Phase 0 verification notes

Everything below was read from chain or from the vendored source in this directory,
at Ethereum mainnet block **26,170,919** (2026-10-12). The parameter dump is
`data/v4_params.json`; regenerate with `liqex.ingest.v4_params.read_all_spokes`.

Do not cite the Aave governance forum ranges for V4 liquidation parameters. They
do not describe anything that shipped (see Q4).

---

## Q1. Is `collateralFactor` in `liquidationPenalty` per-reserve or aggregate?

**Per collateral reserve.** `LiquidationLogic` L387 reads
`params.collateralDynConfig.collateralFactor`, and `ISpoke.DynamicReserveConfig`
is keyed `(reserveId, dynamicConfigKey)`. The aggregate figure
(`UserAccountData.avgCollateralFactor`) exists but is not what sizes the penalty.

Consequence: the liquidation penalty — and therefore how much debt V4 repays to
reach its target — depends on *which* collateral is being seized, not on the
position as a whole.

## Q2. How does V4 define the health factor? Does the risk premium affect it?

`UserAccountData` is `(riskPremium, avgCollateralFactor, healthFactor,
totalCollateralValue, totalDebtValueRay, activeCollateralCount, borrowCount)`.

The risk premium affects the health factor **indirectly, through debt**. A user's
debt has two components — `getUserDebt` returns `(drawn, premium)` and the docs
state "the total debt of the user is the sum of drawn debt and premium debt".
`riskPremium` (BPS, per user, derived from the `collateralRisk` of the reserves
they hold) drives premium accrual, so a higher premium means more debt and a lower
health factor.

**It is inert in production.** `collateralRisk == 0` on all 75 reserves across all
13 live spokes, so `riskPremium == 0` for every user and premium debt is zero. The
counterfactual can therefore ignore it today. `test_v4_differential.py` pins the
live configs so this assumption breaks loudly if governance switches it on.

## Q3. Are V3 `liquidationThreshold` and V4 `collateralFactor` equivalent?

**Same role in the solvency test, but V4 has only one factor where V3 has two.**

V3 separates `ltv` (borrow capacity) from `liquidationThreshold` (solvency), and
the gap between them is a deliberate buffer: a position can stop being able to
borrow well before it becomes liquidatable. `ISpoke.sol` has no `ltv`,
`loanToValue` or `borrowFactor` — `collateralFactor` alone appears in both
`avgCollateralFactor` (health factor) and `liquidationPenalty`.

So carrying the V3 liquidation threshold across as the V4 collateral factor maps
like-for-like on the solvency side, which is the side the counterfactual needs.
It is still a judgement call, which is why `counterfactual.resolve_config` supports
both `"v3_threshold"` and `"preset"` and `PresetSweep.sign_is_consistent` reports
when the choice changes the conclusion. On the base case it does not (see F4).

V3 Core values read from `AaveProtocolDataProvider.getReserveConfigurationData`
at the same block. V4's factors are equal to or looser than V3's thresholds:

| asset | V3 ltv | V3 LT | V3 bonus | V4 CF |
|---|---|---|---|---|
| WETH | 8050 | 8300 | 10500 | 8600 (BlueChip), 8300 (Main) |
| wstETH | 7850 | 8100 | 10600 | 8550 (BlueChip), 9550 (LidoE) |
| WBTC | 7300 | 7800 | 10500 | 8450 (BlueChip), 7800 (Main) |

Note `Main`'s WETH collateral factor is *identical* to V3's liquidation threshold
(8300), so for that spoke the mapping question is moot. Note also that the V3
fixtures in `tests/fixtures.py` use LT 8250, which is synthetic — the real Core
value is 8300.

## Q4. What are the real spoke parameters?

13 live spokes, 75 reserves, 31 of them usable as collateral. Three production
facts contradict the premise the project started from:

1. **The dynamic bonus is flat.** `liquidationBonusFactor` takes only the values
   8000, 9000 and 10000. The widest min-to-max bonus spread on any live
   collateral reserve is **130bps** (PaxgGold/PAXG: 10520 → 10650); most are
   under 85bps and the 10000 spokes have a spread of exactly zero, where the
   interpolation is a no-op. V4's Dutch-auction bonus is not meaningfully
   operating on mainnet.
2. **Max bonuses are small.** Range 1.00% (LidoE/wstETH, EtherFiE/weETH) to 8.33%
   (Main/AAVE). The governance discussion debated 18%–28%; nothing near that
   exists. V4's feasibility ceiling
   (`maxLiquidationBonus * collateralFactor < 1`) has at least 238bps of headroom
   on every live reserve, so it never binds in practice.
3. **Target health factors are much higher than debated.** 1.0137 (LidoE) to
   1.3075 (Gold); 1.174 on BlueChip and 1.24 on Main. The debated range was
   1.02–1.14. This is now the decisive parameter — see F4.

## Q5. rsETH after the April 2026 deadlock

`KelpE` spoke (`0x3131FE68C4722e726fe6B2819ED68e514395B9a4`) still lists rsETH as
reserve 0, but with `collateralFactor = 0` at `dynamicConfigKey = 1`. Its sibling
e-spokes carry `collateralFactor = 9550` at key 2 for the same kind of asset
(`LidoE`/wstETH, `EtherFiE`/weETH). Governance disabled collateral eligibility
rather than delisting the reserve.

---

## Verified on-chain, not just read

`ISpoke.getLiquidationBonus(reserveId, user, healthFactor)` exposes
`calculateLiquidationBonus` as a view, so the bonus curve is checkable against
mainnet without a fork or a real liquidation. The port matches **198/198**
exactly across 6 spokes, 22 collateral reserves and 9 health factors, including
both revert boundaries (`tests/test_v4_differential.py`).

That differential found a real defect in the port: the Python version clamped to
the minimum bonus for `HF >= 1e18`, but the contract has no upper clamp —
`HEALTH_FACTOR_LIQUIDATION_THRESHOLD - healthFactor` is checked arithmetic and
panics with `0x11` above 1e18. Now modelled as `v4_rules.BonusUnderflow`. The
branch is unreachable from `liquidationCall`, which already requires HF < 1, but
an unreachable revert inside bonus interpolation is exactly the shape of the bug
that deadlocked rsETH, so it is asserted rather than smoothed over.
