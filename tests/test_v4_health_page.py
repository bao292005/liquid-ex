"""The V4 Health page, driven headlessly with a fake RPC and a hand-made position (offline)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from liqex.engine.v4_account import account
from tests.test_v4_account import position, usdc_debt, weth

PAGE = Path(__file__).resolve().parents[1] / "src" / "liqex" / "app" / "pages" / "4_V4_Health.py"
WALLET = "0x" + "ab" * 20


def _verified(pos):
    """Pretend the spoke reported exactly what the engine computes."""
    return replace(pos, chain=account(pos))


@pytest.fixture
def page(monkeypatch):
    import streamlit as st

    import liqex.chain.rpc as rpc_mod
    import liqex.ingest.v4_position as pos_mod

    class FakeRpc:
        def block_number(self):
            return 123_456

    state = {"positions": []}
    monkeypatch.setattr(rpc_mod, "ArchiveRpc", lambda *a, **k: FakeRpc())
    monkeypatch.setattr(pos_mod, "read_v4_wallet", lambda rpc, user, block: state["positions"])
    st.cache_resource.clear()

    def open_page(positions):
        state["positions"] = positions
        at = AppTest.from_file(str(PAGE), default_timeout=60)
        at.run()
        at.text_input[0].input(WALLET)
        at.button[0].click()
        at.run()
        return at

    yield open_page
    st.cache_resource.clear()


def _text(at) -> str:
    return " ".join(
        [m.value for m in at.markdown]
        + [c.value for c in at.caption]
        + [e.value for e in at.error]
        + [w.value for w in at.warning]
        + [i.value for i in at.info]
        + [s.value for s in at.success]
    )


def test_bad_address_is_rejected(page):
    at = page([])
    at.text_input[0].input("0x12")
    at.button[0].click()
    at.run()
    assert at.error and not at.exception


def test_wallet_without_positions(page):
    at = page([])
    assert not at.exception and any("123,456" in i.value for i in at.info)


def test_healthy_wallet_shows_metrics_rescue_and_scenarios(page):
    at = page([_verified(position(weth(), usdc_debt()))])
    assert not at.exception
    assert next(m.label for m in at.metric).startswith("Chỉ số sức khỏe")
    assert any("trùng từng chữ số" in c.value for c in at.caption)
    assert len(at.slider) == 2  # WETH and USDC, both funded
    assert at.select_slider, "target-HF picker is missing"
    assert len(at.dataframe) >= 3  # holdings, rescue, quick drops


def test_a_mismatch_with_the_chain_hides_the_advice(page):
    pos = position(weth(), usdc_debt())
    bad = replace(pos, chain=replace(account(pos), health_factor=account(pos).health_factor + 1))
    at = page([bad])
    assert not at.exception
    assert any("lệch" in e.value for e in at.error)
    assert len(at.slider) == 0 and not at.select_slider


def test_an_empty_collateral_reserve_gets_no_slider(page):
    empty = replace(weth(rid=2, amount=0), supplied_shares=0, collateral_assets=0)
    at = page([_verified(position(weth(rid=0), empty, usdc_debt()))])
    assert not at.exception
    assert len(at.slider) == 2  # the funded WETH and the debt, not the empty reserve


def test_moving_a_slider_into_liquidation_shows_the_outcome(page):
    at = page([_verified(position(weth(), usdc_debt()))])
    next(s for s in at.slider if s.label.startswith("WETH")).set_value(-20).run()
    assert not at.exception
    text = _text(at)
    assert "Người thanh lý trả" in text and "thưởng" in text


def test_bad_debt_is_reported_when_the_collateral_runs_out(page):
    at = page([_verified(position(weth(), usdc_debt()))])
    next(s for s in at.slider if s.label.startswith("WETH")).set_value(-60).run()
    assert not at.exception
    assert any("nợ xấu" in e.value for e in at.error)


def test_premium_triggers_a_warning(page):
    at = page([_verified(position(weth(), usdc_debt(premium_shares=100 * 10**6)))])
    assert not at.exception
    assert any("premium" in w.value for w in at.warning)
