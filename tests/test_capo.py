"""Oracle-vs-exchange-rate detector, offline: the on-chain reads are replaced by fixed numbers."""

from __future__ import annotations

from dataclasses import replace

import pytest

from liqex.config.addresses import V3_CORE
from liqex.forensics import capo
from liqex.forensics.capo import YIELD_ASSETS, check_position, compare, yield_asset
from tests.fixtures import WETH, position_of, usdc_debt, weth

WAD = 10**18
WSTETH = "0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0"
TRUE_RATE = 1_228_850_000_000_000_000  # 1.22885 stETH per wstETH
ORACLE_RATE_BAD = 1_193_950_000_000_000_000  # what the oracle reported on 2026-03-10


def _wsteth(price_usd: float):
    return replace(
        weth(price_usd=price_usd), asset=WSTETH, symbol="wstETH", reserve_id=2, decimals=18
    )


def _weth_debt(amount: float = 10.0):
    r = weth(price_usd=2_000.0, as_collateral=False)
    return replace(
        r, scaled_a_token_balance=0, scaled_variable_debt=int(amount * 10**18), is_borrowed=True
    )


def _position(oracle_rate: int, debt_eth: float = 10.0):
    price = oracle_rate * 2_000 / WAD
    return position_of(_wsteth(price), _weth_debt(debt_eth))


@pytest.fixture
def real_rate(monkeypatch):
    monkeypatch.setattr(capo, "true_rate", lambda rpc, asset, block: TRUE_RATE)


def test_agreeing_oracle_is_not_anomalous():
    asset = yield_asset(WSTETH)
    check = compare(asset, TRUE_RATE * 2_000 * 10**8 // WAD, 2_000 * 10**8, TRUE_RATE)
    assert abs(check.deviation_bps) <= 1 and not check.anomalous


def test_march_2026_numbers_are_flagged():
    asset = yield_asset(WSTETH)
    price = ORACLE_RATE_BAD * 2_000 * 10**8 // WAD
    check = compare(asset, price, 2_000 * 10**8, TRUE_RATE)
    assert check.deviation_bps == pytest.approx(-284, abs=1) and check.anomalous


def test_overpriced_oracle_is_flagged_too():
    asset = yield_asset(WSTETH)
    check = compare(asset, 2_100 * 10**8 * 125 // 100, 2_000 * 10**8, TRUE_RATE)
    assert check.deviation_bps > 0 and check.anomalous


def test_registry_lookup_is_case_insensitive_and_unknown_is_none():
    assert yield_asset(WSTETH.lower()).symbol == "wstETH"
    assert yield_asset(WETH) is None
    assert len({a.token.lower() for a in YIELD_ASSETS}) == len(YIELD_ASSETS)


def test_underpriced_collateral_makes_the_liquidation_wrongful(real_rate):
    # 10 wstETH at the bad rate: 10 * 2387.9 * 0.825 = 19,700 vs 20,000 debt -> HF ~0.985
    [report] = check_position(None, V3_CORE, _position(ORACLE_RATE_BAD))
    assert report.role == "collateral" and report.check.anomalous
    assert report.hf_as_priced < WAD <= report.hf_corrected
    assert report.wrongful


def test_a_position_that_is_unhealthy_at_the_true_rate_is_not_wrongful(real_rate):
    # Debt so large that even the real rate cannot save it: flagged oracle, but not the cause.
    [report] = check_position(None, V3_CORE, _position(ORACLE_RATE_BAD, debt_eth=14.0))
    assert report.check.anomalous and report.hf_corrected < WAD
    assert not report.wrongful


def test_healthy_oracle_gives_a_report_but_no_anomaly(real_rate):
    [report] = check_position(None, V3_CORE, _position(TRUE_RATE))
    assert not report.check.anomalous and not report.wrongful


def test_positions_without_yield_assets_are_skipped(real_rate):
    assert check_position(None, V3_CORE, position_of(weth(), usdc_debt())) == []


def test_base_price_falls_back_to_the_oracle_when_position_lacks_it(real_rate, monkeypatch):
    monkeypatch.setattr(capo, "oracle_price", lambda rpc, market, asset, block: 2_000 * 10**8)
    pos = position_of(_wsteth(ORACLE_RATE_BAD * 2_000 / WAD))  # no WETH reserve at all
    [report] = check_position(None, V3_CORE, pos)
    assert report.check.deviation_bps == pytest.approx(-284, abs=1)


# --- Gate 4 golden cases (need an archive RPC) ---------------------------------------------


@pytest.mark.network
def test_golden_oracle_flags_wsteth_during_the_march_2026_incident():
    from liqex.chain.rpc import ArchiveRpc
    from liqex.forensics.capo import check_at_block

    rpc, asset = ArchiveRpc(), yield_asset(WSTETH)
    assert not check_at_block(rpc, V3_CORE, asset, 24_626_333).anomalous  # before
    during = check_at_block(rpc, V3_CORE, asset, 24_626_929)
    assert during.anomalous and during.deviation_bps == pytest.approx(-284, abs=2)
    assert not check_at_block(rpc, V3_CORE, asset, 24_628_121).anomalous  # after


@pytest.mark.network
def test_golden_liquidation_in_the_incident_is_wrongful():
    from liqex.chain.rpc import ArchiveRpc
    from liqex.forensics.reconstruct import reconstruct

    rpc = ArchiveRpc()
    tx = "0x9064b507f16bd8b85fb5aea0185153b01fa23b3205f7153f986e5107ce988a9c"
    user = "0x4f962bb0ea0785c539f8ab52a17f1f873ddc355f"
    rec = reconstruct(rpc, V3_CORE, tx, user=user)
    [report] = [r for r in check_position(rpc, V3_CORE, rec.pre) if r.check.symbol == "wstETH"]
    assert report.wrongful and report.role == "collateral"
    assert report.hf_as_priced < WAD <= report.hf_corrected
