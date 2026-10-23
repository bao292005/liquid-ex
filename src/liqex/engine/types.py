"""Value types describing a position at one block, and liquidation outcomes.

Everything is stored as the protocol stores it: integers in WAD / RAY / bps / base
currency units. Floats appear only at the presentation boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field

BASE_CURRENCY_DECIMALS = 8  # Aave Ethereum prices are USD with 8 decimals


@dataclass(frozen=True)
class ReserveState:
    """One reserve as it applied to one user at one block."""

    asset: str
    symbol: str
    decimals: int
    reserve_id: int

    price: int
    """Oracle price in base currency (8 decimals), exactly as the pool read it."""

    ltv: int
    liquidation_threshold: int
    liquidation_bonus: int
    """bps offset by PERCENTAGE_FACTOR: 10500 means a 5% bonus."""
    liquidation_protocol_fee: int
    """Share of the bonus taken by the treasury, in bps."""

    normalized_income: int
    """``pool.getReserveNormalizedIncome`` (RAY), already time-extrapolated."""
    normalized_debt: int
    """``pool.getReserveNormalizedVariableDebt`` (RAY)."""

    scaled_a_token_balance: int = 0
    scaled_variable_debt: int = 0

    used_as_collateral: bool = False
    is_borrowed: bool = False

    @property
    def asset_unit(self) -> int:
        return 10**self.decimals


@dataclass(frozen=True)
class EModeCategory:
    category_id: int
    ltv: int = 0
    liquidation_threshold: int = 0
    liquidation_bonus: int = 0
    collateral_bitmap: int = 0
    label: str = ""

    def allows_collateral(self, reserve_id: int) -> bool:
        return bool(self.collateral_bitmap >> reserve_id & 1)


NO_EMODE = EModeCategory(category_id=0)


@dataclass(frozen=True)
class PositionState:
    """Full user position at a block: the input to every calculation."""

    user: str
    block: int
    market: str
    reserves: tuple[ReserveState, ...]
    emode: EModeCategory = NO_EMODE
    timestamp: int | None = None

    def reserve(self, asset: str) -> ReserveState:
        key = asset.lower()
        for r in self.reserves:
            if r.asset.lower() == key:
                return r
        raise KeyError(f"{asset} is not part of {self.user}'s position at block {self.block}")

    @property
    def collaterals(self) -> tuple[ReserveState, ...]:
        return tuple(r for r in self.reserves if r.used_as_collateral)

    @property
    def debts(self) -> tuple[ReserveState, ...]:
        return tuple(r for r in self.reserves if r.is_borrowed)


@dataclass(frozen=True)
class AccountData:
    """Mirror of ``pool.getUserAccountData`` so the two can be compared directly."""

    total_collateral_base: int
    total_debt_base: int
    avg_ltv: int
    avg_liquidation_threshold: int
    health_factor: int
    has_zero_ltv_collateral: bool = False


@dataclass(frozen=True)
class LiquidationOutcome:
    """Result of one liquidation call, actual or counterfactual."""

    collateral_asset: str
    debt_asset: str

    debt_to_liquidate: int
    """Debt actually repaid, in debt-asset units."""
    collateral_to_liquidator: int
    """Collateral paid out to the liquidator, net of the protocol fee."""
    protocol_fee: int
    """Collateral diverted to the treasury, in collateral-asset units."""

    liquidation_bonus: int
    """bps offset by PERCENTAGE_FACTOR, as applied."""
    close_factor_capped: bool = False
    forced_full_by_dust: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def collateral_seized(self) -> int:
        """Total collateral leaving the borrower: liquidator payout plus protocol fee."""
        return self.collateral_to_liquidator + self.protocol_fee


@dataclass(frozen=True)
class ValuedOutcome:
    """A :class:`LiquidationOutcome` priced in base currency for comparison."""

    outcome: LiquidationOutcome
    debt_repaid_base: int
    collateral_seized_base: int
    protocol_fee_base: int

    @property
    def bonus_base(self) -> int:
        """Value the borrower lost beyond the debt relief they received."""
        return self.collateral_seized_base - self.debt_repaid_base
