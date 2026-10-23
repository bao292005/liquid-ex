from __future__ import annotations

import pytest

from liqex.engine import v3_rules as v3
from liqex.engine.survival import repay_needed, top_up_needed
from tests.fixtures import USDC, WETH, position_of, usdc_debt, weth

ONE = 10**18


def _underwater():
    # 10 WETH @ $1,700 x LT 82.5% = $14,025 vs $17,000 debt: HF ~0.825
    return position_of(weth(price_usd=1_700.0), usdc_debt())


def _hf_after_top_up(position, amount):
    r = position.reserve(WETH)
    from dataclasses import replace

    r2 = replace(r, scaled_a_token_balance=r.scaled_a_token_balance + amount)
    return v3.calculate_account_data(
        replace(position, reserves=tuple(r2 if x.asset == WETH else x for x in position.reserves))
    ).health_factor


def test_underwater_position_is_liquidatable_to_begin_with():
    assert _underwater() and v3.calculate_account_data(_underwater()).health_factor < ONE


def test_top_up_is_the_exact_minimum():
    pos = _underwater()
    res = top_up_needed(pos, WETH)
    assert res.reachable and res.hf_before < ONE <= res.hf_after
    assert _hf_after_top_up(pos, res.amount) >= ONE
    assert _hf_after_top_up(pos, res.amount - 1) < ONE


def test_top_up_size_matches_closed_form_within_a_wei_of_rounding():
    # Need weighted collateral 17,000: 17,000 / 0.825 = $20,606.06 -> 12.1212 WETH at $1,700
    res = top_up_needed(_underwater(), WETH)
    assert res.amount / 10**18 == pytest.approx(17_000 / 0.825 / 1_700 - 10, rel=1e-6)
    assert res.amount_base / 1e8 == pytest.approx(res.amount / 1e18 * 1_700, rel=1e-6)


def test_higher_target_needs_more():
    base = top_up_needed(_underwater(), WETH).amount
    assert top_up_needed(_underwater(), WETH, target_hf=11 * 10**17).amount > base


def test_repay_is_the_exact_minimum():
    pos = _underwater()
    res = repay_needed(pos, USDC)
    assert res.reachable and res.hf_before < ONE <= res.hf_after
    # Closed form: debt must fall to weighted collateral 14,025 -> repay 2,975 USDC.
    assert res.amount / 10**6 == pytest.approx(17_000 - 14_025, abs=0.01)
    assert res.amount_base / 1e8 == pytest.approx(res.amount / 1e6, abs=0.01)


def test_healthy_position_needs_nothing():
    pos = position_of(weth(amount=20.0), usdc_debt())  # $33,000 weighted vs $17,000 debt
    assert v3.calculate_account_data(pos).health_factor > ONE
    assert top_up_needed(pos, WETH).amount == 0
    assert repay_needed(pos, USDC).amount == 0


def test_wrong_reserve_kind_is_reported_not_raised():
    pos = _underwater()
    assert not top_up_needed(pos, USDC).reachable  # debt asset is not collateral
    assert not repay_needed(pos, WETH).reachable  # collateral asset is not borrowed
    assert "not" in repay_needed(pos, WETH).note


def test_zero_threshold_collateral_cannot_help():
    pos = position_of(weth(price_usd=1_700.0, liquidation_threshold=0), usdc_debt())
    res = top_up_needed(pos, WETH)
    assert not res.reachable and "zero liquidation threshold" in res.note


def test_repay_never_asks_for_more_than_the_debt():
    pos = position_of(weth(price_usd=100.0), usdc_debt())  # deeply insolvent
    res = repay_needed(pos, USDC)
    assert res.reachable and res.amount <= 17_000 * 10**6


def test_emode_threshold_is_respected():
    from liqex.engine.types import EModeCategory

    emode = EModeCategory(
        category_id=1, ltv=9_000, liquidation_threshold=9_300, collateral_bitmap=1 << 0
    )
    plain = top_up_needed(position_of(weth(price_usd=1_700.0), usdc_debt()), WETH)
    boosted = top_up_needed(position_of(weth(price_usd=1_700.0), usdc_debt(), emode=emode), WETH)
    # eMode: weighted = $15,810 vs debt 17,000, so a smaller top-up suffices.
    assert boosted.amount < plain.amount
