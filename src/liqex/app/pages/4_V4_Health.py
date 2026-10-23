"""Is a wallet safe on Aave V4? Live health factor, price stress test and the minimum rescue."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from liqex.app.i18n import language_selector, t
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V4_SPOKES
from liqex.engine.math import RAY, WAD
from liqex.engine.v4_account import (
    MAX_UINT,
    NEUTRAL_BPS,
    V4Position,
    account,
    default_pair,
    fall_to_liquidation,
    repay_for_target,
    rise_to_liquidation,
    shocked,
    simulate_liquidation,
    top_up_for_target,
)
from liqex.engine.v4_liquidation import to_value
from liqex.ingest.v4_position import read_v4_wallet
from liqex.ingest.wallet import valid_address

load_dotenv()
st.set_page_config(page_title="Aave V4 health", layout="wide")
language_selector()
st.title(t("h4_title"))
st.markdown(t("h4_intro"))


@st.cache_resource
def _rpc() -> ArchiveRpc:
    return ArchiveRpc()


def usd(value: int) -> float:
    return value / 10**26


def money(value_usd: float) -> str:
    return f"${value_usd:,.2f}"


def md(text: str) -> str:
    """A bare ``$`` starts a math span in markdown."""
    return text.replace("$", "\\$")


def hf_text(hf: int) -> str:
    return "-" if hf == MAX_UINT else f"{hf / 1e18:.3f}"


def units(amount: int, decimals: int) -> str:
    return f"{amount / 10**decimals:,.4f}"


def funded(pos: V4Position):
    """Holdings that carry a balance. A reserve can be switched on as collateral and be empty."""
    return [
        h
        for h in pos.holdings
        if (h.is_collateral and h.collateral_assets > 0) or (h.is_borrowing and h.debt_ray() > 0)
    ]


def render_band(hf: int) -> None:
    if hf < WAD:
        st.error(t("h4_band_liq"))
    elif hf < 11 * WAD // 10:
        st.warning(t("h4_band_edge"))
    elif hf < 13 * WAD // 10:
        st.info(t("h4_band_watch"))
    else:
        st.success(t("h4_band_ok"))
    st.caption(t("h4_band_note"))


def render_check(pos: V4Position) -> bool:
    """Compare the local maths with what the spoke itself reports; warn loudly on any gap."""
    local, chain = account(pos), pos.chain
    same = (
        chain is not None
        and local.health_factor == chain.health_factor
        and local.debt_value_ray == chain.debt_value_ray
        and local.collateral_value == chain.collateral_value
    )
    if same:
        st.caption(t("h4_check_ok"))
    else:
        st.error(
            t(
                "h4_check_bad",
                local=hf_text(local.health_factor),
                chain=hf_text(chain.health_factor) if chain else "?",
            )
        )
    if pos.risk_premium > 0 or any(h.premium_shares > 0 for h in pos.holdings):
        st.warning(t("h4_premium_warn"))
    return same


def holdings_table(pos: V4Position) -> pd.DataFrame:
    rows = []
    for h in pos.holdings:
        if h.is_collateral and h.collateral_assets > 0:
            value = to_value(h.collateral_assets, h.decimals, h.price)
            rows.append((h, t("h4_role_collateral"), h.collateral_assets, value))
        if h.is_borrowing and h.debt_ray() > 0:
            debt_units = -(-h.debt_ray() // RAY)
            rows.append(
                (h, t("h4_role_debt"), debt_units, to_value(debt_units, h.decimals, h.price))
            )
    return pd.DataFrame(
        [
            {
                t("h4_col_asset"): h.symbol,
                t("h4_col_role"): role,
                t("h4_col_amount"): units(amount, h.decimals),
                t("h4_col_usd"): money(usd(value)),
                t("h4_col_price"): money(h.price / 1e8),
            }
            for h, role, amount, value in rows
        ]
    )


def render_rescue(pos: V4Position, key: str) -> None:
    st.subheader(t("h4_rescue_h"))
    st.caption(t("h4_rescue_howto"))
    pick = st.select_slider(
        t("h4_rescue_target"), options=[1.0, 1.1, 1.2, 1.5, 2.0], value=1.2, key=f"{key}_target"
    )
    target = round(pick * 100) * 10**16
    if account(pos).health_factor >= target:
        st.write(t("h4_rescue_safe"))
        return
    rows = []
    for h in pos.collaterals:
        if h.collateral_factor > 0:
            rows.append((t("h4_act_topup"), h, top_up_for_target(pos, h.reserve_id, target)))
    for h in pos.debts:
        rows.append((t("h4_act_repay"), h, repay_for_target(pos, h.reserve_id, target)))
    shown = [
        {
            t("h4_col_action"): action,
            t("h4_col_asset"): h.symbol,
            t("h4_col_amount"): units(r.amount, h.decimals) if r.reachable else "-",
            t("h4_col_usd"): money(usd(r.amount_value)) if r.reachable else "-",
            t("h4_col_hf_after"): hf_text(r.hf_after) if r.reachable else "-",
            t("h4_col_note"): "" if r.reachable else r.note,
        }
        for action, h, r in rows
    ]
    if not any(r.reachable for _, _, r in rows):
        st.write(t("h4_rescue_none"))
    st.dataframe(pd.DataFrame(shown), hide_index=True)


def render_stress(pos: V4Position, key: str) -> None:
    st.subheader(t("h4_stress_h"))
    st.caption(t("h4_stress_howto"))
    now = account(pos)

    st.markdown(f"**{t('h4_quick')}**")
    quick = []
    for drop in (10, 20, 30, 40, 50):
        mult = NEUTRAL_BPS - drop * 100
        hf = account(shocked(pos, {h.reserve_id: mult for h in pos.collaterals})).health_factor
        quick.append(
            {
                t("h4_col_drop"): f"-{drop}%",
                t("h4_hf"): hf_text(hf),
                t("h4_col_state"): t("h4_state_ok") if hf >= WAD else t("h4_state_liq"),
            }
        )
    st.dataframe(pd.DataFrame(quick), hide_index=True)

    moves = {}
    held = funded(pos)
    cols = st.columns(max(len(held), 1))
    for col, h in zip(cols, held, strict=False):
        with col:
            pct = st.slider(t("h4_slider", sym=h.symbol), -80, 100, 0, key=f"{key}_{h.reserve_id}")
        moves[h.reserve_id] = NEUTRAL_BPS + pct * 100
    scenario = shocked(pos, moves)
    result = account(scenario)
    st.markdown(
        md(t("h4_scenario_hf", hf=hf_text(result.health_factor), now=hf_text(now.health_factor)))
    )
    if result.health_factor >= WAD:
        st.success(t("h4_scenario_safe"))
        return

    st.markdown(f"#### {t('h4_liq_h')}")
    pair = default_pair(scenario)
    if pair is None:
        return
    try:
        liq = simulate_liquidation(scenario, *pair)
    except Exception as exc:  # noqa: BLE001 - show the reason instead of crashing the page
        st.error(t("h4_liq_error", err=exc))
        return
    if liq is None:
        return
    c, d = scenario.holding(pair[0]), scenario.holding(pair[1])
    fields = {
        "debt": units(liq.debt_repaid, d.decimals),
        "dsym": d.symbol,
        "coll": units(liq.collateral_removed, c.decimals),
        "csym": c.symbol,
        "coll_usd": md(money(usd(liq.collateral_value))),
        "bonus": f"{liq.realised_bonus_rate * 100:.2f}",
    }
    if liq.bad_debt:
        st.markdown(t("h4_liq_taken", **fields))
    elif liq.fully_closed:
        st.markdown(t("h4_liq_closed", **fields))
    else:
        after = "-" if liq.health_factor_after is None else hf_text(liq.health_factor_after)
        st.markdown(t("h4_liq_text", hf_after=after, **fields))
    if liq.bad_debt:
        st.error(md(t("h4_liq_bad", unpaid=money(usd(liq.unpaid_value)))))
    st.caption(t("h4_liq_pair", csym=c.symbol, dsym=d.symbol))


def render_position(pos: V4Position) -> None:
    key = f"h4_{pos.spoke}"
    acct = account(pos)
    verified = render_check(pos)

    c1, c2, c3 = st.columns(3)
    c1.metric(t("h4_hf"), hf_text(acct.health_factor))
    c2.metric(t("h4_collateral"), money(usd(acct.collateral_value)))
    c3.metric(t("h4_debt"), money(usd(acct.debt_value_ray // RAY)))

    st.markdown(f"#### {t('h4_holdings')}")
    st.dataframe(holdings_table(pos), hide_index=True)

    if not acct.has_debt:
        st.info(t("h4_no_debt"))
        return
    render_band(acct.health_factor)
    st.write(t("h4_target_note", target=hf_text(pos.target_health_factor)))

    fall = fall_to_liquidation(pos)
    if fall.status == "safe":
        st.markdown(t("h4_fall", pct=f"{abs(fall.change_pct):.2f}"))
    for h in pos.debts:
        rise = rise_to_liquidation(pos, {h.reserve_id})
        if rise.status == "safe" and rise.change_pct is not None and rise.change_pct <= 200:
            st.markdown(t("h4_rise", sym=h.symbol, pct=f"{rise.change_pct:.2f}"))

    if verified:
        render_rescue(pos, key)
        render_stress(pos, key)


address = st.text_input(t("h4_address"), placeholder="0x...").strip()
if st.button(t("h4_check")):
    if not valid_address(address):
        st.error(t("h4_bad_address"))
        st.stop()
    rpc = _rpc()
    head = rpc.block_number()
    with st.spinner(t("h4_reading", n=len(V4_SPOKES))):
        positions = read_v4_wallet(rpc, address, head)
    st.session_state["h4_result"] = {"address": address, "block": head, "positions": positions}

result = st.session_state.get("h4_result")
if result:
    st.markdown(t("h4_block", block=f"{result['block']:,}"))
    if not result["positions"]:
        st.info(t("h4_none", block=f"{result['block']:,}"))
    else:
        tabs = st.tabs([p.spoke for p in result["positions"]])
        for tab, pos in zip(tabs, result["positions"], strict=True):
            with tab:
                render_position(pos)
    st.caption(t("h4_disclaimer"))
