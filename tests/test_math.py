"""Unit tests for the fixed-point ports.

The expected values here are derived from the Solidity definitions, not from a
reimplementation, so they catch the half-up-vs-directional mistake that would
otherwise only surface as a wei-level mismatch during differential testing.
"""

import pytest

from liqex.engine import math as m


class TestPrimitives:
    def test_mul_div_down_truncates(self):
        assert m.mul_div_down(7, 3, 2) == 10  # 21/2 = 10.5 -> 10

    def test_mul_div_up_rounds_away_from_zero(self):
        assert m.mul_div_up(7, 3, 2) == 11
        assert m.mul_div_up(4, 2, 2) == 4  # exact division must not add one

    def test_div_up(self):
        assert m.div_up(10, 3) == 4
        assert m.div_up(9, 3) == 3

    def test_zero_floor_sub_clamps(self):
        assert m.zero_floor_sub(5, 8) == 0
        assert m.zero_floor_sub(8, 5) == 3


class TestV3HalfUp:
    def test_percent_mul_rounds_half_up(self):
        # value*pct = 1.5 before division -> half-up gives 2
        assert m.v3_percent_mul(3, m.PERCENTAGE_FACTOR // 2) == 2
        assert m.v3_percent_mul_floor(3, m.PERCENTAGE_FACTOR // 2) == 1
        assert m.v3_percent_mul_ceil(3, m.PERCENTAGE_FACTOR // 2) == 2

    def test_percent_mul_identity(self):
        assert m.v3_percent_mul(12345, m.PERCENTAGE_FACTOR) == 12345

    def test_liquidation_bonus_5_percent(self):
        # V3 encodes bonus as bps+10000, so 10500 means "pay out 105%".
        assert m.v3_percent_mul(1_000_000, 10_500) == 1_050_000

    def test_ray_mul_is_half_up(self):
        assert m.v3_ray_mul(1, m.RAY // 2) == 1  # 0.5 -> 1
        assert m.v3_ray_mul_floor(1, m.RAY // 2) == 0

    def test_ray_mul_div_roundtrip_identity(self):
        scaled, index = 123_456_789_012_345_678, int(1.0345e27)
        assert m.v3_ray_div(m.v3_ray_mul(scaled, index), index) == pytest.approx(scaled, abs=2)

    def test_ray_to_wad_half_up(self):
        assert m.ray_to_wad(m.RAY) == m.WAD
        assert m.ray_to_wad(m.RAY // 2) == m.WAD // 2
        assert m.ray_to_wad(5 * 10**8) == 1  # exactly half a wad-unit rounds up

    def test_wad_to_ray(self):
        assert m.wad_to_ray(m.WAD) == m.RAY


class TestV4Directional:
    def test_percent_mul_has_no_half_up(self):
        # Same input as the V3 test: V4 must truncate, not round to 2.
        assert m.v4_percent_mul_down(3, m.PERCENTAGE_FACTOR // 2) == 1
        assert m.v4_percent_mul_up(3, m.PERCENTAGE_FACTOR // 2) == 2

    def test_bps_to_wad(self):
        assert m.bps_to_wad(10_000) == m.WAD
        assert m.bps_to_wad(10_500) == 105 * 10**16
        assert m.bps_to_wad(11_800) == 118 * 10**16

    def test_bps_to_ray(self):
        assert m.bps_to_ray(10_000) == m.RAY

    def test_to_wad_and_back(self):
        assert m.from_wad_down(m.to_wad(42)) == 42

    def test_from_ray_up(self):
        assert m.from_ray_up(m.RAY + 1) == 2
        assert m.from_ray_up(m.RAY) == 1
        assert m.from_ray_up(0) == 0

    def test_round_ray_up(self):
        assert m.round_ray_up(m.RAY + 1) == 2 * m.RAY
        assert m.round_ray_up(m.RAY) == m.RAY

    def test_ray_mul_directions_differ_by_at_most_one(self):
        a, b = 10**26 + 7, 3 * 10**26 + 11
        down, up = m.v4_ray_mul_down(a, b), m.v4_ray_mul_up(a, b)
        assert up - down == 1


class TestVersionsDiverge:
    """A regression guard: if these ever agree, someone aliased the implementations."""

    def test_percent_mul_differs_on_a_tie(self):
        value, pct = 3, m.PERCENTAGE_FACTOR // 2
        assert m.v3_percent_mul(value, pct) != m.v4_percent_mul_down(value, pct)
