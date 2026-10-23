"""Explain one Aave V3 (Ethereum Core) liquidation transaction."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from liqex.app.i18n import language_selector, t
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine import v3_rules as v3
from liqex.engine.survival import repay_needed, top_up_needed
from liqex.forensics.capo import check_position
from liqex.forensics.reconstruct import explain_tx
from liqex.forensics.timeline import blocks_below_one, hf_timeline
from liqex.forensics.transfers import check_against_transfers
from liqex.forensics.v4_what_if import actual_v3_outcome, load_spoke_configs, what_if_v4
from liqex.ingest.v3_liquidations import liquidations_in_tx
from liqex.ingest.v3_position import read_account_data, read_reserve_registry

load_dotenv()
st.set_page_config(page_title="Explain a liquidation", layout="wide")
language_selector()
st.title(t("page_title"))
st.caption(t("hint_primer"))


def usd(v: int) -> str:
    return f"${v / 1e8:,.2f}"  # base currency has 8 decimals


def usd_md(v: int) -> str:
    """Like :func:`usd` but safe inside markdown, where a bare ``$`` starts a math span."""
    return usd(v).replace("$", "\\$")


def short(address: str) -> str:
    return f"{address[:6]}…{address[-4:]}"


def hf(v: int) -> str:
    return f"{v / 1e18:.5f}"


@st.cache_resource
def _rpc() -> ArchiveRpc:
    return ArchiveRpc()


tx_hash = st.text_input(t("tx_input"), placeholder="0x...", key="tx_input").strip()
if not tx_hash:
    st.stop()

rpc = _rpc()
try:
    events = liquidations_in_tx(rpc, tx_hash, V3_CORE.pool)
except Exception as exc:  # noqa: BLE001 - surface any RPC/shape problem to the user
    st.error(t("tx_error", err=exc))
    st.stop()
if not events:
    st.warning(t("tx_none"))
    st.stop()

event = events[0]
if len(events) > 1:
    labels = [f"{e.user} (log {e.log_index})" for e in events]
    event = events[labels.index(st.selectbox(t("tx_several"), labels))]

with st.spinner(t("spinner")):
    rec, ex = explain_tx(rpc, V3_CORE, tx_hash, user=event.user, log_index=event.log_index)

w, x, pre = ex.waterfall, ex.excess, rec.pre
coll, debt = pre.reserve(event.collateral_asset), pre.reserve(event.debt_asset)
chain_hf = read_account_data(rpc, V3_CORE, event.user, event.block - 1).health_factor

st.subheader(t("subheader", coll=coll.symbol, debt=debt.symbol, block=f"{event.block:,}"))

account = v3.calculate_account_data(pre)
st.markdown(f"#### {t('story_h')}")
st.markdown(
    t(
        "story",
        user=short(event.user),
        liq=short(event.liquidator),
        tc=usd_md(account.total_collateral_base),
        td=usd_md(account.total_debt_base),
        hf=hf(ex.health_factor_before),
        debt_amt=f"{event.debt_to_cover / debt.asset_unit:,.2f}",
        debt_sym=debt.symbol,
        repaid=usd_md(w.collateral_seized_base - w.bonus_base),
        coll_amt=f"{event.liquidated_collateral_amount / coll.asset_unit:,.4f}",
        coll_sym=coll.symbol,
        bonus=usd_md(w.bonus_base),
        fee=usd_md(w.protocol_fee_base),
        liq_bonus=usd_md(w.liquidator_bonus_base),
    )
)

c1, c2, c3, c4 = st.columns(4)
c1.metric(t("m_hf"), hf(ex.health_factor_before), help=t("help_hf"))
c2.metric(t("m_debt"), usd(w.collateral_seized_base - w.bonus_base), help=t("help_debt"))
c3.metric(t("m_seized"), usd(w.collateral_seized_base), help=t("help_seized"))
c4.metric(t("m_bonus"), usd(w.liquidator_bonus_base), help=t("help_bonus"))

if ex.health_factor_before < 10**18 <= chain_hf:
    st.info(t("oracle_note", chain=hf(chain_hf), tx=hf(ex.health_factor_before)))

for rep in check_position(rpc, V3_CORE, pre):
    if not rep.check.anomalous:
        continue
    fields = {
        "sym": rep.check.symbol,
        "dev": f"{rep.check.deviation_bps / 100:+.2f}",
        "oracle": f"{rep.check.oracle_ratio / 1e18:.5f}",
        "real": f"{rep.check.true_ratio / 1e18:.5f}",
        "hf_priced": hf(rep.hf_as_priced),
        "hf_fixed": hf(rep.hf_corrected),
    }
    if rep.wrongful:
        st.error(t("capo_wrongful", **fields))
    else:
        st.warning(t("capo_anomaly", **fields))
    st.caption(t("capo_howto"))

st.markdown(f"#### {t('h_money')}")
repaid_base = w.collateral_seized_base - w.bonus_base
st.dataframe(
    pd.DataFrame(
        [
            (t("row_debt"), usd(repaid_base)),
            (t("row_bonus_liq"), usd(w.liquidator_bonus_base)),
            (t("row_bonus_fee"), usd(w.protocol_fee_base)),
            (t("row_total"), usd(w.collateral_seized_base)),
        ],
        columns=["", "USD"],
    ),
    hide_index=True,
)
st.caption(t("money_howto"))

st.markdown(f"#### {t('h_excess')}")
st.caption(t("excess_howto"))
if not x.minimum.reachable:
    st.warning(t("unreachable"))
else:
    d = debt.asset_unit
    st.write(
        t(
            "excess_text",
            minimum=f"{x.minimum.debt_to_cover / d:,.2f}",
            sym=debt.symbol,
            actual=f"{w.debt_repaid / d:,.2f}",
            ratio=f"{x.over_liquidation_ratio:,.1f}",
        )
    )
    e1, e2 = st.columns(2)
    e1.metric(t("m_excess_coll"), usd(x.excess_collateral_base))
    e2.metric(t("m_excess_bonus"), usd(x.excess_bonus_base))
    st.info(t("excess_real", xb=usd_md(x.excess_bonus_base), xc=usd_md(x.excess_collateral_base)))
    fig = go.Figure(
        go.Bar(
            x=[t("bar_n1"), t("bar_tx"), t("bar_actual"), t("bar_min")],
            y=[
                chain_hf / 1e18,
                ex.health_factor_before / 1e18,
                x.actual_hf_after / 1e18,
                x.minimum_hf_after / 1e18,
            ],
        )
    )
    fig.add_hline(y=1.0, line_dash="dash")
    fig.update_layout(yaxis_title=t("axis_hf"), height=320)
    st.plotly_chart(fig, width="stretch")
    st.caption(t("chart_howto"))

TIMELINE_STEP = 5
st.markdown(f"#### {t('h_timeline')}")
with st.spinner(t("spinner")):
    points = [
        p
        for p in hf_timeline(rpc, V3_CORE, event.user, event.block, step=TIMELINE_STEP)
        if p.health_factor is not None
    ]
if not points:
    st.write(t("timeline_empty"))
else:
    st.caption(t("timeline_howto", step=TIMELINE_STEP, minutes=round(40 * TIMELINE_STEP * 12 / 60)))
    fig_tl = go.Figure(
        go.Scatter(
            x=[-p.blocks_before for p in points],
            y=[p.health_factor / 1e18 for p in points],
            mode="lines+markers",
        )
    )
    fig_tl.add_trace(
        go.Scatter(
            x=[0],
            y=[ex.health_factor_before / 1e18],
            mode="markers",
            marker={"symbol": "star", "size": 14, "color": "red"},
            name=t("timeline_tx"),
        )
    )
    fig_tl.add_hline(y=1.0, line_dash="dash")
    fig_tl.update_layout(
        xaxis_title=t("timeline_block"), yaxis_title=t("axis_hf"), height=320, showlegend=False
    )
    st.plotly_chart(fig_tl, width="stretch")
    reach = blocks_below_one(points)
    if reach is not None:
        st.info(t("timeline_below", n=reach, sec=reach * 12))

st.markdown(f"#### {t('h_rescue')}")
st.caption(t("rescue_howto"))
rescues = [top_up_needed(pre, r.asset) for r in pre.collaterals] + [
    repay_needed(pre, r.asset) for r in pre.debts
]
usable = [r for r in rescues if r.reachable]
if usable and all(r.amount == 0 for r in usable):
    st.write(t("rescue_none"))
elif usable:
    unit = {r.asset: r.asset_unit for r in pre.reserves}
    st.dataframe(
        pd.DataFrame(
            [
                {
                    t("col_action"): t("rescue_topup") if r.kind == "top_up" else t("rescue_repay"),
                    t("col_asset"): r.symbol,
                    t("col_amount"): f"{r.amount / unit[r.asset]:,.6f}",
                    t("col_usd"): usd(r.amount_base),
                    t("col_hf_after"): hf(r.hf_after),
                }
                for r in sorted(usable, key=lambda r: r.amount_base)
            ]
        ),
        hide_index=True,
    )
    cheapest_topup = min(
        (r for r in usable if r.kind == "top_up"), key=lambda r: r.amount_base, default=None
    )
    if cheapest_topup is not None:
        st.info(
            t(
                "rescue_vs_loss",
                topup=usd_md(cheapest_topup.amount_base),
                bonus=usd_md(w.bonus_base),
                seized=usd_md(w.collateral_seized_base),
            )
        )

st.markdown(f"#### {t('h_v4')}")
st.caption(t("v4_caption"))
st.caption(t("v4_howto"))
try:
    configs = load_spoke_configs(coll.symbol)
except FileNotFoundError:
    configs = []
if not configs:
    st.write(t("v4_none", sym=coll.symbol))
else:
    v3_actual = actual_v3_outcome(event, w.protocol_fee, coll.liquidation_bonus)
    rows = what_if_v4(pre, event, v3_actual, configs)
    table = []
    for row in rows:
        r = row.result
        if r is None:
            table.append({t("col_spoke"): row.spoke, t("col_verdict"): t("v4_na", why=row.skipped)})
            continue
        table.append(
            {
                t("col_spoke"): row.spoke,
                t("col_loss_v3"): usd(r.borrower_loss_v3_base),
                t("col_loss_v4"): usd(r.borrower_loss_v4_base),
                t("col_saves"): usd(r.loss_delta_base),
                t("col_seized_v3"): usd(r.v3_collateral_seized_base),
                t("col_seized_v4"): usd(r.v4_collateral_seized_base),
                t("col_debt_v3"): usd(r.v3_debt_repaid_base),
                t("col_debt_v4"): usd(r.v4_debt_repaid_base),
                t("col_bonus_v4"): f"{(r.v4_bonus_bps - 10_000) / 100:.2f}%",
                t("col_verdict"): t("v4_worse") if r.v4_is_worse else t("v4_better"),
            }
        )
    st.dataframe(pd.DataFrame(table), hide_index=True)
    st.caption(t("v4_scale_caveat"))
    if len({r.result.v4_is_worse for r in rows if r.result is not None}) > 1:
        st.warning(t("v4_flip"))

with st.expander(t("h_verify")):
    st.caption(t("verify_howto"))
    registry = read_reserve_registry(rpc, V3_CORE, event.block - 1)
    a_token = next(r.a_token for r in registry.values() if r.asset == event.collateral_asset)
    check = check_against_transfers(rpc.get_transaction_receipt(tx_hash), event, w, a_token)
    st.write(t("verify_engine", ok=w.engine_matches_event))
    st.write(
        t(
            "verify_transfers",
            debt=check.debt_paid,
            coll=check.collateral_received,
            fee=check.protocol_fee_moved,
        )
    )
