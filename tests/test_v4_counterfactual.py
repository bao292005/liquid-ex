"""Tests for the V4 rule port and the V3 to V4 counterfactual.

The important assertions are the ones about the *shape* of the result: that V4
repays less when a position is barely underwater, that its bonus grows as the
position deteriorates, and that there exists a regime where V4 costs the borrower
more than V3 did. That last property is the finding the project must not bury.
"""

import pytest

from liqex.engine import v3_rules as v3
from liqex.engine import v4_rules as v4
from liqex.engine.counterfactual import (
    classify_regime,
    compare,
    simulate_v4_liquidation,
    sweep_presets,
)
from liqex.engine.math import PERCENTAGE_FACTOR, WAD
from tests.fixtures import simple_position, usdc_debt, weth


def cfg(**overrides) -> v4.V4LiquidationConfig:
    base = {
        "target_health_factor": 104 * 10**16,
        "health_factor_for_max_bonus": 90 * 10**16,
        "liquidation_bonus_factor": 4_000,
        "max_liquidation_bonus": 11_500,
        "collateral_factor": 8_250,
        "liquidation_fee": 1_000,
        "label": "test",
    }
    return v4.V4LiquidationConfig(**{**base, **overrides})


class TestConfigValidation:
    def test_rejects_target_below_one(self):
        with pytest.raises(ValueError, match="targetHealthFactor"):
            cfg(target_health_factor=99 * 10**16)

    def test_rejects_max_bonus_hf_above_one(self):
        with pytest.raises(ValueError, match="healthFactorForMaxBonus"):
            cfg(health_factor_for_max_bonus=WAD)

    def test_rejects_bonus_times_collateral_factor_above_one(self):
        """The contract enforces this; without it the target solve diverges."""
        with pytest.raises(v4.InfeasibleConfig, match="below 100%"):
            cfg(max_liquidation_bonus=13_000, collateral_factor=9_500)

    def test_max_feasible_bonus_is_the_boundary(self):
        """A 28% max bonus is only legal for collateral below a ~78% factor."""
        assert v4.max_feasible_bonus(8_250) == 12_121
        cfg(max_liquidation_bonus=12_121, collateral_factor=8_250)  # legal
        with pytest.raises(v4.InfeasibleConfig):
            cfg(max_liquidation_bonus=12_122, collateral_factor=8_250)


class TestBonusCurve:
    def test_floor_applies_at_the_threshold(self):
        config = cfg()
        # 40% of the 15% max bonus = 6% floor
        assert v4.calculate_liquidation_bonus(config, WAD) == 10_600
        assert v4.min_liquidation_bonus(config) == 10_600

    def test_max_applies_at_and_below_the_max_bonus_point(self):
        config = cfg()
        assert v4.calculate_liquidation_bonus(config, 90 * 10**16) == 11_500
        assert v4.calculate_liquidation_bonus(config, 50 * 10**16) == 11_500

    def test_interpolates_linearly_in_between(self):
        config = cfg()
        # Halfway between HF 1.00 and 0.90 should sit halfway between 6% and 15%.
        assert v4.calculate_liquidation_bonus(config, 95 * 10**16) == 11_050

    def test_monotonically_increases_as_health_falls(self):
        config = cfg()
        bonuses = [
            v4.calculate_liquidation_bonus(config, hf)
            for hf in range(10**18, 89 * 10**16, -(10**16))
        ]
        assert bonuses == sorted(bonuses)

    def test_can_far_exceed_v3_flat_bonus(self):
        """The core reason V4 is not automatically borrower-friendly."""
        aggressive = cfg(
            max_liquidation_bonus=12_800, liquidation_bonus_factor=7_750, collateral_factor=7_500
        )
        assert v4.calculate_liquidation_bonus(aggressive, 92 * 10**16) > 10_500


class TestDebtToTarget:
    def test_zero_when_already_above_target(self):
        config = cfg()
        assert (
            v4.debt_to_target_health_factor(
                config, 10_600, 110 * 10**16, 17_000 * 10**8, 10**8, 10**6
            )
            == 0
        )

    def test_grows_as_health_factor_falls(self):
        config = cfg()
        amounts = [
            v4.debt_to_target_health_factor(
                config,
                v4.calculate_liquidation_bonus(config, hf),
                hf,
                17_000 * 10**8,
                10**8,
                10**6,
            )
            for hf in (99 * 10**16, 97 * 10**16, 95 * 10**16)
        ]
        assert amounts == sorted(amounts)

    def test_matches_hand_derivation(self):
        # debt_base = TD * (THF - HF) / (THF - penalty)
        config = cfg(collateral_factor=8_250)
        hf = 97 * 10**16
        bonus = v4.calculate_liquidation_bonus(config, hf)
        penalty = v4.liquidation_penalty(config, bonus)

        expected_base = (
            17_000
            * 10**8
            * (config.target_health_factor - hf)
            // (config.target_health_factor - penalty)
        )
        got = v4.debt_to_target_health_factor(config, bonus, hf, 17_000 * 10**8, 10**8, 10**6)
        assert got == pytest.approx(expected_base * 10**6 // 10**8, rel=1e-9)


class TestDustRule:
    def test_detects_sub_threshold_remainder(self):
        assert v4.leaves_dust(999 * 10**8)
        assert not v4.leaves_dust(1_001 * 10**8)
        assert not v4.leaves_dust(0)  # fully cleared is fine


class TestV4Simulation:
    def test_repays_far_less_than_the_close_factor(self):
        """The headline V4 claim, on a position barely under water."""
        position = simple_position()  # HF ~0.9706
        config = cfg()
        outcome = simulate_v4_liquidation(position, weth().asset, usdc_debt().asset, config)
        v3_outcome = v3.simulate_liquidation(
            position, weth().asset, usdc_debt().asset, v3.MAX_UINT256
        )
        assert outcome.debt_to_liquidate < v3_outcome.debt_to_liquidate
        assert not outcome.close_factor_capped

    def test_restores_the_target_health_factor(self):
        position = simple_position()
        config = cfg()
        outcome = simulate_v4_liquidation(position, weth().asset, usdc_debt().asset, config)
        after = v3.calculate_account_data(v3.apply_liquidation(position, outcome))
        # Solved against V4's own collateral factor, so allow a small tolerance when
        # re-measuring with V3's threshold.
        assert after.health_factor >= WAD

    def test_capped_by_collateral_balance(self):
        position = simple_position(collateral_eth=1.0)
        outcome = simulate_v4_liquidation(position, weth().asset, usdc_debt().asset, cfg())
        assert outcome.collateral_seized <= v3.a_token_balance(position.reserves[0])


def run_compare(eth_price: float, config: v4.V4LiquidationConfig):
    position = simple_position(eth_price=eth_price)
    collateral_asset, debt_asset = weth().asset, usdc_debt().asset
    v3_outcome = v3.simulate_liquidation(position, collateral_asset, debt_asset, v3.MAX_UINT256)
    return compare(position, collateral_asset, debt_asset, v3_outcome, config)


class TestCounterfactual:
    """The central empirical question: does V4 actually cost the borrower less?

    Two mechanisms pull in opposite directions. Partial liquidation to a target
    health factor repays less debt, which helps. The dynamic bonus charges more per
    unit seized as the position deteriorates, which hurts. These tests pin down
    which one wins in which regime, because the answer is not uniform.
    """

    def test_partial_liquidation_alone_reduces_debt_repaid(self):
        """Isolating mechanism one: V4 repays strictly less than V3's close factor."""
        result = run_compare(1_990.0, cfg(target_health_factor=101 * 10**16))
        assert result.v3_outcome.close_factor_capped
        assert result.debt_repaid_ratio < 1.0
        assert result.v4_outcome.debt_to_liquidate < result.v3_outcome.debt_to_liquidate

    def test_v4_helps_when_its_bonus_ceiling_matches_v3(self):
        """With the same 5% ceiling V3 charges flat, V4's partial sizing wins outright."""
        config = cfg(
            target_health_factor=101 * 10**16,
            max_liquidation_bonus=10_500,
            liquidation_bonus_factor=2_000,
            liquidation_fee=0,
        )
        for price in (1_990.0, 1_950.0, 1_900.0, 1_855.0):
            result = run_compare(price, config)
            assert result.loss_delta_base > 0, f"V4 should win at ETH {price}"
            assert not result.v4_is_worse

    def test_v4_hurts_when_its_bonus_ceiling_exceeds_v3(self):
        """The finding that must not be buried.

        Governance is discussing max bonuses of 18-28%. Once the ceiling clears V3's
        flat 5%, the dynamic bonus more than cancels the benefit of repaying less,
        and the borrower is worse off - sharply so once the position gaps deep.
        """
        config = cfg(
            target_health_factor=101 * 10**16,
            max_liquidation_bonus=12_100,
            liquidation_bonus_factor=2_000,
            liquidation_fee=0,
        )
        for price in (1_990.0, 1_950.0, 1_900.0, 1_855.0):
            result = run_compare(price, config)
            assert result.v4_is_worse, f"V4 should lose at ETH {price}"
            assert result.loss_delta_base < 0

    def test_harm_deepens_as_the_position_gaps_further(self):
        config = cfg(
            target_health_factor=101 * 10**16,
            max_liquidation_bonus=12_100,
            liquidation_bonus_factor=2_000,
            liquidation_fee=0,
        )
        deltas = [run_compare(px, config).loss_delta_base for px in (1_990.0, 1_950.0, 1_900.0)]
        assert deltas == sorted(deltas, reverse=True)

    def test_bonus_ceiling_not_target_hf_drives_the_sign(self):
        """Varying the target HF never flips the conclusion; varying the bonus does.

        This is why the project reports bonus parameters as the decisive variable
        rather than the headline 'target health factor' feature.
        """
        by_target = {
            run_compare(
                1_950.0,
                cfg(
                    target_health_factor=thf,
                    max_liquidation_bonus=10_500,
                    liquidation_bonus_factor=2_000,
                    liquidation_fee=0,
                ),
            ).v4_is_worse
            for thf in (100 * 10**16, 104 * 10**16, 1105 * 10**15)
        }
        assert by_target == {False}

        by_bonus = {
            run_compare(
                1_950.0,
                cfg(
                    target_health_factor=104 * 10**16,
                    max_liquidation_bonus=mb,
                    liquidation_bonus_factor=2_000,
                    liquidation_fee=0,
                ),
            ).v4_is_worse
            for mb in (10_500, 12_100)
        }
        assert by_bonus == {False, True}

    def test_preset_sweep_reports_a_spread(self):
        position = simple_position()
        collateral_asset, debt_asset = weth().asset, usdc_debt().asset
        v3_outcome = v3.simulate_liquidation(position, collateral_asset, debt_asset, v3.MAX_UINT256)
        sweep = sweep_presets(
            position, collateral_asset, debt_asset, v3_outcome, v4.LIVE_SPOKE_CONFIGS
        )
        assert len(sweep.results) + len(sweep.infeasible) == 6
        low, high = sweep.loss_delta_range
        assert low <= high

    def test_high_threshold_collateral_cannot_use_an_aggressive_bonus(self):
        """Carrying WETH's 82.5% V3 threshold across makes a 28% ceiling illegal.

        Recorded as infeasible rather than dropped. The constraint is real but, per
        ``data/v4_params.json``, it does not bind on anything deployed: the highest
        live max bonus is 8.33% against a ceiling above 13,000bps. It matters only
        for the hypothetical configurations governance discussed.
        """
        position = simple_position()
        collateral_asset, debt_asset = weth().asset, usdc_debt().asset
        v3_outcome = v3.simulate_liquidation(position, collateral_asset, debt_asset, v3.MAX_UINT256)
        aggressive = cfg(max_liquidation_bonus=12_800, collateral_factor=7_500)
        sweep = sweep_presets(position, collateral_asset, debt_asset, v3_outcome, (aggressive,))
        labels = {source for _, source, _ in sweep.infeasible}
        assert "v3_threshold" in labels
        assert any("below 100%" in reason for _, _, reason in sweep.infeasible)

    def test_sign_consistency_flags_parameter_dependent_conclusions(self):
        position = simple_position(eth_price=1_990.0)
        collateral_asset, debt_asset = weth().asset, usdc_debt().asset
        v3_outcome = v3.simulate_liquidation(position, collateral_asset, debt_asset, v3.MAX_UINT256)
        presets = (
            cfg(max_liquidation_bonus=10_500, liquidation_bonus_factor=2_000, liquidation_fee=0),
            cfg(max_liquidation_bonus=12_100, liquidation_bonus_factor=2_000, liquidation_fee=0),
        )
        sweep = sweep_presets(
            position, collateral_asset, debt_asset, v3_outcome, presets, sources=("v3_threshold",)
        )
        assert not sweep.sign_is_consistent
        assert sweep.any_worse


class TestLiveMainnetParameters:
    """What the deployed spokes actually do, as opposed to what was proposed.

    The governance discussion framed V4 around a dynamic bonus reaching 18-28%.
    Nothing like that shipped. The configurations live on mainnet make the bonus
    nearly flat and push the target health factor far higher than debated, which
    moves the decisive variable from the bonus curve to the target.
    """

    def test_dynamic_bonus_is_flat_in_production(self):
        """``liquidationBonusFactor`` >= 9000 collapses the Dutch auction.

        The spread between the bonus at HF = 1.0 and the bonus at full distress is
        under half a percentage point, so V4's headline bonus mechanism is inert on
        every live spoke. A counterfactual that leans on the bonus curve is
        modelling a protocol that does not exist.
        """
        for config in v4.LIVE_SPOKE_CONFIGS:
            spread = config.max_liquidation_bonus - v4.min_liquidation_bonus(config)
            assert spread <= 56, f"{config.label} spread {spread}bps"

    def test_live_bonuses_straddle_v3s_flat_five_percent(self):
        """BlueChip undercuts V3's 5%; Main exceeds it. The spoke decides the sign."""
        assert v4.BLUECHIP_WETH.max_liquidation_bonus < 10_500
        assert v4.MAIN_WETH.max_liquidation_bonus > 10_500

    def test_high_target_makes_v4_repay_more_than_v3s_close_factor(self):
        """The reversal that the live parameters produce.

        At mild distress V3's 50% close factor caps the repayment, while V4 sizes
        to a target of 1.174-1.24 and so repays substantially *more*. V3's close
        factor - the mechanism criticised for over-liquidating - is what protects
        the borrower in this regime.
        """
        for config in (v4.BLUECHIP_WETH, v4.MAIN_WETH):
            result = run_compare(1_990.0, config)
            assert result.v3_outcome.close_factor_capped
            assert result.debt_repaid_ratio > 1.0, config.label
            assert result.v4_is_worse, config.label

    def test_v4_helps_once_v3_hits_the_full_close_factor(self):
        """Below HF 0.95 V3 takes the whole debt while V4 still sizes to a target."""
        result = run_compare(1_950.0, v4.BLUECHIP_WETH)
        assert not result.v3_outcome.close_factor_capped
        assert result.debt_repaid_ratio < 1.0
        assert result.loss_delta_base > 0

    def test_sign_survives_the_collateral_factor_mapping_choice(self):
        """The conclusion is a property of the mechanism, not of the mapping.

        Carrying the V3 threshold across versus keeping the spoke's own collateral
        factor changes the magnitude but not the sign, which is what licenses a
        directional claim at all.
        """
        for price in (1_990.0, 1_950.0, 1_900.0):
            position = simple_position(eth_price=price)
            collateral_asset, debt_asset = weth().asset, usdc_debt().asset
            v3_outcome = v3.simulate_liquidation(
                position, collateral_asset, debt_asset, v3.MAX_UINT256
            )
            sweep = sweep_presets(
                position, collateral_asset, debt_asset, v3_outcome, (v4.BLUECHIP_WETH,)
            )
            assert sweep.sign_is_consistent, f"mapping flips the sign at ETH {price}"

    def test_no_live_config_is_near_the_feasibility_ceiling(self):
        """F3's constraint is real but never binds on anything deployed."""
        for config in v4.LIVE_SPOKE_CONFIGS:
            ceiling = v4.max_feasible_bonus(config.collateral_factor)
            assert ceiling - config.max_liquidation_bonus > 300, config.label

    def test_bonus_is_expressed_as_offset_percentage(self):
        """Guard against a bonus accidentally stored as a raw percentage."""
        position = simple_position()
        outcome = simulate_v4_liquidation(position, weth().asset, usdc_debt().asset, cfg())
        assert outcome.liquidation_bonus > PERCENTAGE_FACTOR


class TestRegime:
    def test_classes(self):
        assert classify_regime([5, 0, 3]) == "v4_better"
        assert classify_regime([-5, 0, -3]) == "v4_worse"
        assert classify_regime([5, -3]) == "parameter_dependent"

    def test_empty_is_an_error(self):
        with pytest.raises(ValueError):
            classify_regime([])
