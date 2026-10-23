"""List the liquidations of one wallet inside a chosen block window (Aave V3 Core)."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from liqex.app.i18n import language_selector, t
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.ingest.v3_position import read_erc20_metadata
from liqex.ingest.wallet import (
    PRESET_WINDOWS,
    Window,
    find_liquidations,
    recent_window,
    valid_address,
)

load_dotenv()
st.set_page_config(page_title="Wallet", layout="wide")
language_selector()
st.title(t("w_title"))
st.markdown(t("w_intro"))


@st.cache_resource
def _rpc() -> ArchiveRpc:
    return ArchiveRpc()


def _amount(rpc: ArchiveRpc, asset: str, raw: int, block: int) -> str:
    symbol, decimals = read_erc20_metadata(rpc, asset, block)
    return f"{raw / 10**decimals:,.4f} {symbol}"


address = st.text_input(t("w_address"), placeholder="0x...").strip()
labels = [w.label for w in PRESET_WINDOWS] + [t("w_recent")]
choice = st.selectbox(t("w_window"), labels)
days = st.slider(t("w_days"), 1, 14, 3) if choice == t("w_recent") else 0

if st.button(t("w_search")):
    if not valid_address(address):
        st.error(t("w_bad_address"))
        st.stop()
    rpc = _rpc()
    if days:
        window: Window = recent_window(rpc.block_number(), days)
    else:
        window = PRESET_WINDOWS[labels.index(choice)]
    bar = st.progress(0.0)
    events = find_liquidations(rpc, V3_CORE, address, window, progress=bar.progress)
    bar.empty()

    rows = []
    for e in events:
        stamp = dt.datetime.fromtimestamp(rpc.get_block_timestamp(e.block), dt.UTC)
        rows.append(
            {
                "tx": e.tx_hash,
                t("w_col_time"): stamp.strftime("%Y-%m-%d %H:%M"),
                t("w_col_block"): e.block,
                t("w_col_collateral"): _amount(
                    rpc, e.collateral_asset, e.liquidated_collateral_amount, e.block - 1
                ),
                t("w_col_debt"): _amount(rpc, e.debt_asset, e.debt_to_cover, e.block - 1),
            }
        )
    st.session_state["wallet_result"] = {"window": window, "rows": rows}

result = st.session_state.get("wallet_result")
if result:
    w = result["window"]
    st.caption(t("w_searched", label=w.label, lo=w.from_block, hi=w.to_block, n=f"{w.blocks:,}"))
    if not result["rows"]:
        st.info(t("w_none"))
    else:
        st.success(t("w_found", n=len(result["rows"])))
        table = pd.DataFrame(result["rows"]).rename(columns={"tx": t("w_col_tx")})
        st.dataframe(table, hide_index=True)
        tx_col = t("w_col_tx")
        picked = st.selectbox(t("w_pick"), list(table[tx_col]))
        if st.button(t("w_open")):
            st.session_state["tx_input"] = picked  # the Explain page's text_input reads this key
            st.switch_page("pages/1_Explain.py")
