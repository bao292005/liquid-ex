"""V4 wallet health, price shocks, rescue amounts and liquidation outcome (offline).

The hub is replaced by a 1:1 share/asset conversion, so every number has a closed form that can
be checked by hand. Real hub rounding is covered by the network test at the bottom.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from liqex.engine.math import RAY, WAD
from liqex.engine.v4_account import (
    MAX_UINT,
    NotLiquidatable,
    V4Holding,
    V4Position,
    account,
    active_collateral_count,
    borrow_count,
    default_pair,
    fall_to_liquidation,
    liquidate_and_apply,
    repay_for_target,
    rise_to_liquidation,
    shocked,
    simulate_liquidation,
    top_up_for_target,
)
from liqex.engine.v4_liquidation import HubPreview

ONE_TO_ONE = HubPreview(lambda x: x, lambda x: x, lambda x: x)
USD8 = 10**8


def weth(amount: int = 10, price_usd: int = 2_000, cf: int = 8_000, rid: int = 0) -> V4Holding:
    shares = amount * 10**18
    return V4Holding(
        reserve_id=rid, symbol="WETH", decimals=18, price=price_usd * USD8,
        collateral_factor=cf, max_liquidation_bonus=10_500, liquidation_fee=1_000,
        is_collateral=True, is_borrowing=False, supplied_shares=shares, collateral_assets=shares,
        drawn_shares=0, premium_shares=0, premium_offset_ray=0, drawn_index=RAY, hub=ONE_TO_ONE,
    )  # fmt: skip


def usdc_debt(amount: int = 15_000, rid: int = 1, premium_shares: int = 0) -> V4Holding:
    return V4Holding(
        reserve_id=rid, symbol="USDC", decimals=6, price=USD8,
        collateral_factor=0, max_liquidation_bonus=10_500, liquidation_fee=0,
        is_collateral=False, is_borrowing=True, supplied_shares=0, collateral_assets=0,
        drawn_shares=amount * 10**6, premium_shares=premium_shares, premium_offset_ray=0,
        drawn_index=RAY, hub=ONE_TO_ONE,
    )  # fmt: skip


def position(*holdings: V4Holding, risk_premium: int = 0) -> V4Position:
    return V4Position(
        spoke="Test", user="0x" + "11" * 20, block=100, holdings=holdings,
        target_health_factor=1_100_000_000_000_000_000,
        health_factor_for_max_bonus=900_000_000_000_000_000,
        liquidation_bonus_factor=9_000, risk_premium=risk_premium,
    )  # fmt: skip


def base() -> V4Position:
    # 10 WETH at $2,000 with a collateral factor of 80% against $15,000 of USDC: HF = 16/15
    return position(weth(), usdc_debt())


class TestAccount:
    def test_health_factor_matches_the_hand_calculation(self):
        acct = account(base())
        assert acct.health_factor == pytest.approx(16 / 15 * WAD, rel=1e-12)
        assert acct.debt_value_ray == 15_000 * 10**26 * RAY
        assert acct.collateral_value == 20_000 * 10**26

    def test_no_debt_gives_max_uint(self):
        acct = account(position(weth()))
        assert acct.health_factor == MAX_UINT and not acct.has_debt

    def test_collateral_that_is_switched_off_does_not_count(self):
        off = replace(weth(), is_collateral=False)
        assert account(position(off, usdc_debt())).health_factor == 0

    def test_zero_collateral_factor_does_not_count(self):
        assert account(position(weth(cf=0), usdc_debt())).health_factor == 0

    def test_premium_debt_is_included(self):
        # premium shares at the same index add debt on top of the drawn debt
        with_premium = position(weth(), usdc_debt(premium_shares=1_500 * 10**6))
        assert account(with_premium).debt_value_ray == 16_500 * 10**26 * RAY

    def test_premium_offset_reduces_debt(self):
        debt = replace(
            usdc_debt(premium_shares=1_500 * 10**6), premium_offset_ray=500 * 10**6 * RAY
        )
        assert account(position(weth(), debt)).debt_value_ray == 16_000 * 10**26 * RAY


class TestShock:
    def test_only_the_named_reserves_move(self):
        s = shocked(base(), {0: 5_000})
        assert s.holding(0).price == 1_000 * USD8 and s.holding(1).price == USD8

    def test_shock_clears_the_chain_snapshot(self):
        pos = replace(base(), chain=account(base()))
        assert shocked(pos, {0: 9_000}).chain is None

    def test_halving_the_collateral_halves_the_health_factor(self):
        assert account(shocked(base(), {0: 5_000})).health_factor == pytest.approx(
            8 / 15 * WAD, rel=1e-12
        )


class TestDistance:
    def test_fall_matches_the_closed_form_and_is_the_exact_boundary(self):
        d = fall_to_liquidation(base())
        assert d.status == "safe" and d.multiplier_bps == 9_375  # 15/16 of today's price
        assert account(shocked(base(), {0: 9_375})).health_factor >= WAD
        assert account(shocked(base(), {0: 9_374})).health_factor < WAD
        assert d.change_pct == pytest.approx(-6.25)

    def test_rise_of_the_debt_price(self):
        d = rise_to_liquidation(base())
        assert d.status == "safe"
        assert account(shocked(base(), {1: d.multiplier_bps})).health_factor < WAD
        assert account(shocked(base(), {1: d.multiplier_bps - 1})).health_factor >= WAD
        assert d.multiplier_bps == pytest.approx(10_667, abs=1)

    def test_no_debt(self):
        assert fall_to_liquidation(position(weth())).status == "no_debt"

    def test_already_liquidatable(self):
        assert fall_to_liquidation(shocked(base(), {0: 5_000})).status == "liquidatable"

    def test_one_asset_alone_cannot_trigger_it_when_another_covers_the_debt(self):
        pos = position(weth(rid=0), weth(rid=2, amount=100), usdc_debt())
        assert fall_to_liquidation(pos, {0}).status == "unreachable"
        assert fall_to_liquidation(pos).status == "safe"  # all collateral together can

    def test_debt_price_cannot_reach_it_when_there_is_almost_no_debt(self):
        pos = position(weth(amount=1000), usdc_debt(amount=1))
        assert rise_to_liquidation(pos).status == "unreachable"


class TestRescue:
    def _least(self, pos, make_trial, target):
        """Brute force the least amount that reaches ``target`` (monotone, so bisect)."""
        lo, hi = 0, 10**24
        while lo < hi:
            mid = (lo + hi) // 2
            if account(make_trial(pos, mid)).health_factor >= target:
                hi = mid
            else:
                lo = mid + 1
        return lo

    def test_top_up_reaches_the_target_and_is_within_one_unit_of_the_least(self):
        pos = shocked(base(), {0: 8_000})  # HF below 1
        r = top_up_for_target(pos, 0, WAD)
        assert r.reachable and r.hf_before < WAD <= r.hf_after

        def add(p, a):
            h = p.holding(0)
            return replace(
                p,
                holdings=(
                    replace(h, supplied_shares=h.supplied_shares + a, collateral_assets=h.collateral_assets + a),
                    p.holding(1),
                ),
            )  # fmt: skip

        least = self._least(pos, add, WAD)
        assert least <= r.amount <= least + 2

    def test_higher_target_needs_more(self):
        pos = shocked(base(), {0: 8_000})
        assert top_up_for_target(pos, 0, 12 * WAD // 10).amount > top_up_for_target(pos, 0).amount

    def test_repay_reaches_the_target_and_matches_the_closed_form(self):
        pos = shocked(base(), {0: 8_000})  # weighted 12,800 vs debt 15,000
        r = repay_for_target(pos, 1, WAD)
        assert r.reachable and r.hf_after >= WAD
        assert r.amount == pytest.approx(2_200 * 10**6, abs=2)

    def test_repay_clears_premium_debt_before_drawn_debt(self):
        pos = shocked(
            position(weth(), usdc_debt(amount=10_000, premium_shares=5_000 * 10**6)), {0: 8_000}
        )
        r = repay_for_target(pos, 1, WAD)
        assert r.reachable and r.hf_after >= WAD

    def test_already_safe_needs_nothing(self):
        assert top_up_for_target(base(), 0).amount == 0
        assert repay_for_target(base(), 1).amount == 0

    def test_wrong_kind_of_reserve_is_reported_not_raised(self):
        pos = shocked(base(), {0: 8_000})
        assert not top_up_for_target(pos, 1).reachable  # the debt asset is not collateral
        assert not repay_for_target(pos, 0).reachable  # the collateral asset is not borrowed

    def test_zero_collateral_factor_cannot_help(self):
        pos = shocked(position(weth(cf=0), usdc_debt()), {0: 8_000})
        assert "zero" in top_up_for_target(pos, 0).note

    def test_repaying_everything_is_not_enough_when_collateral_is_worthless(self):
        pos = shocked(position(weth(), usdc_debt(), usdc_debt(amount=50_000, rid=2)), {0: 1_000})
        assert not repay_for_target(pos, 1, WAD).reachable


class TestLiquidation:
    def _stressed(self):
        # WETH at $1,800: weighted 14,400 vs debt 15,000, HF 0.96, collateral is plentiful
        return shocked(base(), {0: 9_000})

    def test_healthy_wallet_cannot_be_liquidated(self):
        assert simulate_liquidation(base(), 0, 1) is None

    def test_liquidation_lifts_health_to_about_the_spoke_target(self):
        r = simulate_liquidation(self._stressed(), 0, 1)
        assert r is not None and not r.fully_closed and not r.bad_debt
        assert r.health_factor_before == pytest.approx(0.96 * WAD, rel=1e-9)
        assert r.health_factor_after == pytest.approx(1.1 * WAD, abs=3 * 10**15)
        assert r.bonus_bps > 10_000 and r.debt_repaid > 0 and r.collateral_removed > 0
        assert r.realised_bonus_rate == pytest.approx((r.bonus_bps - 10_000) / 10_000, abs=1e-3)

    def test_small_debt_is_closed_out_by_the_dust_rule(self):
        # 1 WETH at $1,400 against $1,200: the target repayment would leave under $1,000
        pos = shocked(position(weth(amount=1), usdc_debt(amount=1_200)), {0: 7_000})
        r = simulate_liquidation(pos, 0, 1)
        assert r is not None and r.fully_closed and r.health_factor_after is None
        assert not r.bad_debt

    def test_collateral_that_cannot_cover_the_debt_leaves_bad_debt(self):
        # WETH at $1,500: $15,000 of collateral cannot repay $15,000 of debt plus a 5% bonus
        r = simulate_liquidation(shocked(base(), {0: 7_500}), 0, 1)
        assert r is not None and r.bad_debt and not r.fully_closed
        assert r.collateral_removed == 10 * 10**18  # everything is taken
        assert r.unpaid_value == pytest.approx(714 * 10**26, rel=0.01)

    def test_an_empty_collateral_flag_does_not_prevent_the_deficit(self):
        """Regression: a reserve switched on as collateral but holding nothing must not count."""
        empty = replace(weth(rid=2, amount=0), supplied_shares=0, collateral_assets=0)
        pos = shocked(position(weth(rid=0, amount=10), empty, usdc_debt()), {0: 7_500})
        r = simulate_liquidation(pos, 0, 1)
        assert r is not None and r.bad_debt
        assert active_collateral_count(pos) == 1 and borrow_count(pos) == 1

    def test_other_collateral_prevents_the_deficit_rule(self):
        pos = shocked(
            position(weth(rid=0, amount=10), weth(rid=2, amount=1), usdc_debt()), {0: 4_000}
        )
        r = simulate_liquidation(pos, 0, 1)
        assert r is not None and not r.bad_debt

    def test_same_reserve_on_both_sides_is_refused(self):
        assert simulate_liquidation(self._stressed(), 0, 0) is None

    def test_default_pair_picks_the_biggest_collateral_and_debt(self):
        pos = position(weth(rid=0, amount=1), weth(rid=2, amount=9), usdc_debt(rid=1, amount=5_000))
        assert default_pair(pos) == (2, 1)
        assert default_pair(position(weth())) is None


class TestLiquidateAndApply:
    """``liquidate_and_apply``: one liquidation and the wallet it leaves behind."""

    def _stressed(self):
        return shocked(base(), {0: 9_000})  # HF 0.96, plenty of collateral

    def _check_step(self, before, r, after):
        c0, c1 = before.holding(r.collateral_reserve_id), after.holding(r.collateral_reserve_id)
        d0, d1 = before.holding(r.debt_reserve_id), after.holding(r.debt_reserve_id)
        # 1:1 hub: shares and assets move together, fee included in what leaves the wallet
        assert c1.supplied_shares == c0.supplied_shares - r.collateral_removed >= 0
        assert c1.collateral_assets == c1.supplied_shares
        if not r.bad_debt:
            assert d0.debt_ray() - d1.debt_ray() == r.debt_repaid * RAY
            assert d1.drawn_shares >= 0 and d1.debt_ray() >= 0
            acct = account(after)
            assert r.health_factor_after == (acct.health_factor if acct.has_debt else None)

    def test_result_is_identical_to_simulate_liquidation(self):
        r, _ = liquidate_and_apply(self._stressed(), 0, 1)
        assert r == simulate_liquidation(self._stressed(), 0, 1)

    def test_new_position_reflects_the_amounts_and_matches_account(self):
        pos = self._stressed()
        r, after = liquidate_and_apply(pos, 0, 1)
        self._check_step(pos, r, after)
        assert after.holding(1).is_borrowing and after.holding(0).is_collateral
        assert after.chain is None
        assert account(after).health_factor == pytest.approx(1.1 * WAD, abs=3 * 10**15)

    def test_value_lost_minus_debt_repaid_is_the_bonus(self):
        r, _ = liquidate_and_apply(self._stressed(), 0, 1)
        bonus = r.debt_value * (r.bonus_bps - 10_000) // 10_000
        assert r.collateral_value - r.debt_value > 0
        # collateral is floored and repayment rounded up: a few millionths of a dollar apart
        assert abs((r.collateral_value - r.debt_value) - bonus) <= 3 * 10**20

    def test_default_pair_is_used_when_no_reserves_are_given(self):
        r, _ = liquidate_and_apply(self._stressed())
        assert (r.collateral_reserve_id, r.debt_reserve_id) == (0, 1)

    def test_healthy_wallet_is_reported_and_left_alone(self):
        pos = base()
        with pytest.raises(NotLiquidatable) as e:
            liquidate_and_apply(pos, 0, 1)
        assert e.value.reason == "healthy" and pos == base()
        with pytest.raises(NotLiquidatable) as e:
            liquidate_and_apply(position(weth()), 0, 1)
        assert e.value.reason == "no_debt"

    def test_applying_after_reaching_the_target_changes_nothing(self):
        _, after = liquidate_and_apply(self._stressed(), 0, 1)
        with pytest.raises(NotLiquidatable) as e:
            liquidate_and_apply(after, 0, 1)
        assert e.value.reason == "healthy"

    @pytest.mark.parametrize(
        ("pos_fn", "ids", "ask", "reason"),
        [
            (lambda: shocked(base(), {0: 9_000}), (0, 0), MAX_UINT, "same_reserve"),
            (lambda: shocked(base(), {0: 9_000}), (0, 1), 0, "zero_ask"),
            (lambda: shocked(base(), {0: 9_000}), (1, 0), MAX_UINT, "not_supplied"),
            (
                lambda: shocked(position(weth(), usdc_debt(), replace(weth(rid=2), is_collateral=False)), {0: 9_000}),
                (2, 1), MAX_UINT, "not_collateral",
            ),
            (
                lambda: shocked(position(weth(), usdc_debt(), usdc_debt(rid=2, amount=0)), {0: 9_000}),
                (0, 2), MAX_UINT, "not_borrowed",
            ),
            # a $300 ask would leave $900 (< $1,000 dust): full repayment is forced, the ask reverts
            (lambda: shocked(position(weth(amount=1), usdc_debt(amount=1_200)), {0: 7_000}),
             (0, 1), 300 * 10**6, "must_not_leave_dust"),
        ],
    )  # fmt: skip
    def test_calls_the_contract_would_revert_are_refused(self, pos_fn, ids, ask, reason):
        with pytest.raises(NotLiquidatable) as e:
            liquidate_and_apply(pos_fn(), *ids, ask=ask)
        assert e.value.reason == reason

    def test_repeated_small_liquidations_climb_until_healthy(self):
        pos = self._stressed()
        ask = 1_000 * 10**6
        steps, total_repaid, total_removed = 0, 0, 0
        for _ in range(20):
            if account(pos).health_factor >= WAD:
                break
            r, nxt = liquidate_and_apply(pos, 0, 1, ask=ask)
            self._check_step(pos, r, nxt)
            assert r.debt_repaid <= ask
            assert r.health_factor_after > r.health_factor_before
            total_repaid += r.debt_repaid
            total_removed += r.collateral_removed
            pos, steps = nxt, steps + 1
        assert steps > 1 and account(pos).health_factor >= WAD
        assert pos.holding(1).drawn_shares == 15_000 * 10**6 - total_repaid
        assert pos.holding(0).supplied_shares == 10 * 10**18 - total_removed

    def test_dust_close_out_turns_the_borrow_flag_off(self):
        pos = shocked(position(weth(amount=1), usdc_debt(amount=1_200)), {0: 7_000})
        r, after = liquidate_and_apply(pos, 0, 1)
        assert r.fully_closed and not r.bad_debt
        d = after.holding(1)
        assert d.drawn_shares == 0 and not d.is_borrowing
        assert not account(after).has_debt
        assert after.holding(0).is_collateral and after.holding(0).supplied_shares > 0

    def test_bad_debt_empties_collateral_and_writes_off_every_debt(self):
        pos = shocked(
            position(weth(), usdc_debt(), usdc_debt(rid=2, amount=100), risk_premium=0), {0: 7_500}
        )
        r, after = liquidate_and_apply(pos, 0, 1)
        assert r.bad_debt and r.unpaid_value > 0
        assert r == simulate_liquidation(pos, 0, 1)
        c = after.holding(0)
        assert c.supplied_shares == 0 and c.collateral_assets == 0 and c.is_collateral
        for rid in (1, 2):
            h = after.holding(rid)
            assert h.drawn_shares == 0 and h.debt_ray() == 0 and not h.is_borrowing
        assert not account(after).has_debt and after.risk_premium == 0
        with pytest.raises(NotLiquidatable):
            liquidate_and_apply(after, 0, 1)

    def test_premium_wallet_is_flagged_unverified(self):
        plain, _ = liquidate_and_apply(self._stressed(), 0, 1)
        assert not plain.premium_unverified
        pos = shocked(
            position(weth(), usdc_debt(amount=14_000, premium_shares=1_000 * 10**6), risk_premium=1_000),
            {0: 9_000},
        )  # fmt: skip
        r, after = liquidate_and_apply(pos, 0, 1)
        assert r.premium_unverified
        self._check_step(pos, r, after)
        # premium is repaid before drawn debt (``_calculateDebtToLiquidate``)
        assert after.holding(1).premium_debt_ray() < pos.holding(1).premium_debt_ray()


@pytest.mark.network
def test_local_account_equals_the_spoke_report_on_real_states():
    """A real liquidated wallet, one block before its liquidation: HF, debt and collateral identical."""
    from liqex.chain.rpc import ArchiveRpc
    from liqex.config.addresses import V4_SPOKES_BY_NAME
    from liqex.ingest.v4_liquidations import load_v4_liquidations, spoke_name
    from liqex.ingest.v4_position import read_v4_position

    rpc = ArchiveRpc()
    logs = Path(__file__).resolve().parents[1] / "data" / "v4_liquidation_logs.jsonl"
    events = load_v4_liquidations(logs)
    checked = 0
    for ev in events[::40]:
        pos = read_v4_position(rpc, V4_SPOKES_BY_NAME[spoke_name(ev.spoke)], ev.user, ev.block - 1)
        assert pos is not None
        acct = account(pos)
        assert acct.health_factor == pos.chain.health_factor
        assert acct.debt_value_ray == pos.chain.debt_value_ray
        assert acct.collateral_value == pos.chain.collateral_value
        checked += 1
    assert checked >= 5
