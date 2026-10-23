"""Behavioural tests for the V3 rule port.

These pin down the properties the research depends on: that the health factor
matches the contract's definition, that the close factor thresholds fire on the
documented conditions, and that over-liquidation is real and measurable.
"""

import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.math import RAY, WAD
from liqex.engine.min_necessary import analytic_min_debt_to_cover, minimum_liquidation
from liqex.engine.types import EModeCategory
from tests.fixtures import USD, USDC, WETH, position_of, simple_position, usdc_debt, weth


class TestHealthFactor:
    def test_matches_hand_computed_value(self):
        # 10 WETH at $2,000 with an 82.5% threshold against $17,000 of debt:
        # HF = 20000 * 0.825 / 17000 = 0.970588...
        account = v3.calculate_account_data(simple_position())
        assert account.total_collateral_base == 20_000 * USD
        assert account.total_debt_base == 17_000 * USD
        assert account.avg_liquidation_threshold == 8_250
        assert account.health_factor == pytest.approx(0.9705882 * WAD, rel=1e-6)
        assert v3.is_liquidatable(account)

    def test_no_debt_gives_max_uint(self):
        account = v3.calculate_account_data(position_of(weth()))
        assert account.health_factor == v3.MAX_UINT256

    def test_healthy_position_is_not_liquidatable(self):
        account = v3.calculate_account_data(simple_position(debt_usdc=10_000.0))
        assert account.health_factor > WAD
        assert not v3.is_liquidatable(account)

    def test_debt_rounds_up_and_collateral_rounds_down(self):
        """The protocol always rounds against the user; a non-unit index exposes it."""
        collateral = weth(index=RAY + 10**9, amount=10.0)
        debt = usdc_debt(index=RAY + 10**9, amount=17_000.0)
        # aToken floors, vToken ceils, so the ratio is strictly worse than nominal.
        assert v3.collateral_in_base(collateral) <= 20_000 * USD * (1 + 1e-9) + 1
        assert v3.debt_in_base(debt) >= 17_000 * USD


class TestCloseFactor:
    def test_caps_at_fifty_percent_of_total_debt(self):
        position = simple_position()
        account = v3.calculate_account_data(position)
        max_debt, capped = v3.max_liquidatable_debt(
            position, position.reserves[0], position.reserves[1], account
        )
        assert capped
        assert max_debt == 8_500 * 10**6  # 50% of $17,000, in USDC units

    def test_full_liquidation_below_hf_threshold(self):
        # HF 0.90 < CLOSE_FACTOR_HF_THRESHOLD, so the whole reserve debt is fair game.
        position = simple_position(eth_price=1_855.0)
        account = v3.calculate_account_data(position)
        assert account.health_factor < v3.CLOSE_FACTOR_HF_THRESHOLD

        max_debt, capped = v3.max_liquidatable_debt(
            position, position.reserves[0], position.reserves[1], account
        )
        assert not capped
        assert max_debt == v3.variable_debt_balance(position.reserves[1])

    def test_small_positions_are_fully_liquidatable(self):
        """Below the $2,000 floor the 50% protection disappears entirely."""
        position = simple_position(collateral_eth=0.5, eth_price=2_000.0, debt_usdc=850.0)
        account = v3.calculate_account_data(position)
        max_debt, capped = v3.max_liquidatable_debt(
            position, position.reserves[0], position.reserves[1], account
        )
        assert not capped
        assert max_debt == v3.variable_debt_balance(position.reserves[1])

    def test_threshold_uses_this_reserve_pair_not_whole_position(self):
        """A reserve under $2,000 loses protection even inside a large position."""
        small_debt = usdc_debt(amount=1_500.0)
        position = position_of(weth(amount=10.0), small_debt)
        account = v3.calculate_account_data(position)
        _, capped = v3.max_liquidatable_debt(position, position.reserves[0], small_debt, account)
        assert not capped


class TestCollateralSplit:
    def test_five_percent_bonus_and_protocol_fee(self):
        position = simple_position()
        collateral, debt = position.reserves
        to_liquidator, debt_needed, fee = v3.available_collateral_to_liquidate(
            collateral, debt, 1_000 * 10**6, v3.a_token_balance(collateral), 10_500
        )
        assert debt_needed == 1_000 * 10**6

        # $1,000 of debt buys $1,050 of WETH at $2,000 = 0.525 WETH gross.
        gross = to_liquidator + fee
        assert gross == pytest.approx(0.525 * 10**18, rel=1e-9)
        # 10% of the $50 bonus goes to the treasury.
        assert fee == pytest.approx(0.0025 * 10**18, rel=1e-6)

    def test_capped_by_borrower_balance(self):
        position = simple_position(collateral_eth=1.0)
        collateral, debt = position.reserves
        to_liquidator, debt_needed, fee = v3.available_collateral_to_liquidate(
            collateral, debt, 10_000 * 10**6, v3.a_token_balance(collateral), 10_500
        )
        assert to_liquidator + fee == 10**18  # the entire 1 WETH, nothing more
        assert debt_needed < 10_000 * 10**6

    def test_emode_bonus_overrides_reserve_bonus(self):
        emode = EModeCategory(
            category_id=1,
            ltv=9_300,
            liquidation_threshold=9_500,
            liquidation_bonus=10_100,
            collateral_bitmap=0b1,  # reserve_id 0 (WETH) is eMode collateral
            label="ETH correlated",
        )
        position = simple_position(emode=emode)
        assert v3.effective_liquidation_bonus(position, position.reserves[0]) == 10_100
        assert v3.effective_liquidation_threshold(position, position.reserves[0]) == 9_500

    def test_emode_bitmap_miss_falls_back_to_reserve_params(self):
        emode = EModeCategory(
            category_id=1,
            liquidation_threshold=9_500,
            liquidation_bonus=10_100,
            collateral_bitmap=0b10,
        )
        position = simple_position(emode=emode)
        assert v3.effective_liquidation_bonus(position, position.reserves[0]) == 10_500
        assert v3.effective_liquidation_threshold(position, position.reserves[0]) == 8_250


class TestMinimumNecessary:
    def test_analytic_and_bisection_agree(self):
        position = simple_position()
        seed = analytic_min_debt_to_cover(position, weth().asset, usdc_debt().asset)
        exact = minimum_liquidation(position, weth().asset, usdc_debt().asset)
        assert exact.reachable
        # The closed form is the right answer up to integer rounding.
        assert abs(exact.debt_to_cover - seed) <= max(1, seed // 10**6)

    def test_minimum_actually_restores_health(self):
        position = simple_position()
        result = minimum_liquidation(position, weth().asset, usdc_debt().asset)
        assert result.resulting_health_factor >= WAD

    def test_one_wei_less_is_insufficient(self):
        """Proves the bisection found the true boundary, not merely a safe value."""
        position = simple_position()
        result = minimum_liquidation(position, weth().asset, usdc_debt().asset)
        outcome = v3.simulate_liquidation(
            position, weth().asset, usdc_debt().asset, result.debt_to_cover - 1
        )
        after = v3.calculate_account_data(v3.apply_liquidation(position, outcome))
        assert after.health_factor < WAD

    def test_over_liquidation_is_material(self):
        """The headline claim: the close factor takes roughly twice what is needed."""
        position = simple_position()
        collateral_asset, debt_asset = weth().asset, usdc_debt().asset

        actual = v3.simulate_liquidation(position, collateral_asset, debt_asset, v3.MAX_UINT256)
        minimum = minimum_liquidation(position, collateral_asset, debt_asset)

        assert actual.close_factor_capped
        assert actual.debt_to_liquidate == 8_500 * 10**6
        assert minimum.debt_to_cover == pytest.approx(3_738 * 10**6, rel=1e-3)
        ratio = actual.debt_to_liquidate / minimum.debt_to_cover
        assert 2.2 < ratio < 2.3

    def test_zero_when_already_healthy(self):
        position = simple_position(debt_usdc=10_000.0)
        result = minimum_liquidation(position, weth().asset, usdc_debt().asset)
        assert result.debt_to_cover == 0
        assert result.reachable

    def test_unreachable_when_collateral_is_insufficient(self):
        """A deeply underwater position cannot be fixed by one call at any size."""
        position = simple_position(collateral_eth=10.0, eth_price=1_200.0, debt_usdc=17_000.0)
        account = v3.calculate_account_data(position)
        assert account.health_factor < WAD
        result = minimum_liquidation(position, weth().asset, usdc_debt().asset)
        assert not result.reachable


class TestDustRule:
    def test_flags_a_call_that_would_strand_dust(self):
        """Leaving under $1,000 of debt reverts with MustNotLeaveDust on-chain."""
        position = simple_position(collateral_eth=10.0, eth_price=1_855.0, debt_usdc=17_000.0)
        collateral, debt = position.reserves
        # Repay all but ~$500 of the debt.
        outcome = v3.simulate_liquidation(position, collateral.asset, debt.asset, 16_500 * 10**6)
        assert outcome.forced_full_by_dust
        assert outcome.notes

    def test_does_not_flag_a_full_repayment(self):
        position = simple_position(collateral_eth=10.0, eth_price=1_855.0, debt_usdc=17_000.0)
        collateral, debt = position.reserves
        outcome = v3.simulate_liquidation(
            position, collateral.asset, debt.asset, v3.variable_debt_balance(debt)
        )
        assert not outcome.forced_full_by_dust


class TestApplyLiquidation:
    def test_health_factor_improves(self):
        position = simple_position()
        outcome = v3.simulate_liquidation(position, weth().asset, usdc_debt().asset, v3.MAX_UINT256)
        before = v3.calculate_account_data(position).health_factor
        after = v3.calculate_account_data(v3.apply_liquidation(position, outcome)).health_factor
        assert after > before

    def test_flags_clear_when_a_balance_is_emptied(self):
        position = simple_position(collateral_eth=1.0)
        outcome = v3.simulate_liquidation(position, weth().asset, usdc_debt().asset, v3.MAX_UINT256)
        after = v3.apply_liquidation(position, outcome)
        assert not after.reserve(weth().asset).used_as_collateral
        assert after.reserve(weth().asset).scaled_a_token_balance == 0

    def test_conserves_value_within_rounding(self):
        position = simple_position()
        outcome = v3.simulate_liquidation(position, weth().asset, usdc_debt().asset, v3.MAX_UINT256)
        before = v3.calculate_account_data(position)
        after = v3.calculate_account_data(v3.apply_liquidation(position, outcome))

        debt_cleared = outcome.debt_to_liquidate * usdc_debt().price // 10**6
        collateral_lost = outcome.collateral_seized * weth().price // 10**18

        assert before.total_debt_base - after.total_debt_base == pytest.approx(
            debt_cleared, rel=1e-9
        )
        assert before.total_collateral_base - after.total_collateral_base == pytest.approx(
            collateral_lost, rel=1e-9
        )
        # The borrower's loss is exactly the bonus plus the protocol fee.
        assert collateral_lost > debt_cleared
        assert (collateral_lost - debt_cleared) / debt_cleared == pytest.approx(0.05, rel=1e-3)


class TestBadDebt:
    """``hasNoCollateralLeft``: seizing the last collateral burns every debt as deficit."""

    def _insolvent(self):
        # 1 WETH @ $2,000 against 17,000 USDC of debt: far more debt than collateral.
        return position_of(weth(price_usd=2_000.0, amount=1.0), usdc_debt())

    def _seize_everything(self, pos):
        return v3.simulate_liquidation(pos, WETH, USDC, 2**256 - 1)

    def test_taking_the_last_collateral_is_detected(self):
        pos = self._insolvent()
        out = self._seize_everything(pos)
        assert out.collateral_seized == v3.a_token_balance(pos.reserve(WETH))
        assert v3.leaves_no_collateral(pos, out)

    def test_all_debt_is_burned_and_the_unpaid_part_is_deficit(self):
        pos = self._insolvent()
        out = self._seize_everything(pos)
        after = v3.apply_liquidation(pos, out)
        assert v3.calculate_account_data(after).total_debt_base == 0
        assert not after.reserve(USDC).is_borrowed
        repaid_base = out.debt_to_liquidate * 100  # USDC: 6 decimals, $1 -> 1e8 per 1e6 units
        total_debt = v3.calculate_account_data(pos).total_debt_base
        assert v3.written_off_debt_base(pos, out) == pytest.approx(total_debt - repaid_base, abs=2)
        assert v3.written_off_debt_base(pos, out) > 0

    def test_the_hypothetical_repayment_view_keeps_the_debt(self):
        pos = self._insolvent()
        out = self._seize_everything(pos)
        after = v3.apply_liquidation(pos, out, burn_bad_debt=False)
        assert v3.calculate_account_data(after).total_debt_base > 0

    def test_partial_liquidation_leaves_the_rest_of_the_debt(self):
        pos = position_of(weth(), usdc_debt())  # HF 0.97: 50% close factor, collateral to spare
        out = v3.simulate_liquidation(pos, WETH, USDC, 2**256 - 1)
        assert not v3.leaves_no_collateral(pos, out)
        assert v3.written_off_debt_base(pos, out) == 0
        assert v3.calculate_account_data(v3.apply_liquidation(pos, out)).total_debt_base > 0


@pytest.mark.network
def test_bad_debt_and_closed_out_positions_match_the_chain():
    """Engine's 'debt fully gone after this liquidation' agrees with the chain, case by case.

    End-of-block state also contains later liquidations of the same wallet in that block, so
    wallets liquidated more than once per block are left out of the comparison.
    """
    import collections
    import json
    from pathlib import Path

    from liqex.chain.rpc import ArchiveRpc
    from liqex.config.addresses import V3_CORE
    from liqex.ingest.v3_position import read_account_data

    data = Path(__file__).resolve().parents[1] / "data"
    cohort, src = data / "cohort_cascade_oct2025_final.jsonl", data / "v3core_cascade_oct2025.json"
    if not (cohort.exists() and src.exists()):
        pytest.skip("cohort data not generated")
    per_block = collections.Counter((r["user"], r["block"]) for r in json.loads(src.read_text()))
    rows = [json.loads(line) for line in cohort.open()]
    rows = [r for r in rows if "error" not in r and per_block[(r["user"], r["block"])] == 1]
    closed = [r for r in rows if r["hf_after_v3"] is None]
    still_open = [r for r in rows if r["hf_after_v3"] is not None]
    sample = closed[:12] + still_open[:: max(len(still_open) // 12, 1)][:12]
    assert len(closed) >= 10 and len(sample) >= 20

    rpc = ArchiveRpc()
    wrong = [
        r["tx"]
        for r in sample
        if (read_account_data(rpc, V3_CORE, r["user"], r["block"]).total_debt_base == 0)
        != (r["hf_after_v3"] is None)
    ]
    assert not wrong, wrong
