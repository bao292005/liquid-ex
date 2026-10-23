"""Aggregate view: V3 over-liquidation in two cascades, the V4 counterfactual, and real V4 data."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from liqex.app.i18n import language_selector, t
from liqex.forensics.cohort_stats import (
    Cohort,
    hf_after_table,
    load,
    regime_counts,
    rescue_summary,
    spoke_table,
    v3_excess_ci,
    v3_summary,
    v4_real_summary,
)

DATA = Path(__file__).resolve().parents[4] / "data"
WINDOWS = (  # (label key, cohort file, rescue file)
    ("c_win_control", "cohort_control_dec2025_final.jsonl", "rescue_control_dec2025.jsonl"),
    ("c_win_oct", "cohort_cascade_oct2025_final.jsonl", "rescue_cascade_oct2025.jsonl"),
    ("c_win_jan", "cohort_cascade_jan2026_final.jsonl", "rescue_cascade_jan2026.jsonl"),
)

st.set_page_config(page_title="Cohort", layout="wide")
language_selector()
st.title(t("c_title"))
st.markdown(t("c_intro"))


@st.cache_data
def _cohort(file: str) -> Cohort | None:
    path = DATA / file
    return load(path) if path.exists() else None


@st.cache_data
def _rescue(file: str) -> dict | None:
    path = DATA / file
    return rescue_summary(path) if path.exists() else None


def usd(v: float) -> str:
    return f"${v / 1e6:,.1f}M" if abs(v) >= 1e6 else f"${v:,.0f}"


def pct(x: float | None, digits: int = 1) -> str:
    return "-" if x is None else f"{x:.{digits}f}%"


cohorts = {key: _cohort(file) for key, file, _ in WINDOWS}
if not any(cohorts.values()):
    st.warning(t("c_missing"))
    st.stop()
loaded = {key: c for key, c in cohorts.items() if c is not None}

# -- 1. V3 over-liquidation --------------------------------------------------------------
st.header(t("c_h_v3"))
st.caption(t("c_v3_howto"))
table: dict[str, dict[str, str]] = {}
for key, c in loaded.items():
    s = v3_summary(c)
    table[t(key)] = {
        t("c_row_cases"): f"{s['analysed']:,}",
        t("c_row_repaid"): usd(s["repaid_usd"]),
        t("c_row_over"): f"{s['over_share']:.0%}",
        t("c_row_ratio"): f"{s['over_ratio_median']:.1f}x",
        t("c_row_bonus"): usd(s["excess_bonus_usd"]),
        t("c_row_bonus_rate"): pct(100 * s["excess_bonus_rate"], 2),
        t("c_row_hf"): f"{s['hf_median']:.3f}",
        t("c_row_deep"): f"{s['hf_below_95_share']:.0%}",
        t("c_row_after"): f"{s.get('hf_after_median', float('nan')):.3f}",
        t("c_row_unsafe"): f"{s.get('still_below_1_share', float('nan')):.1%}",
    }
st.dataframe(pd.DataFrame(table))
st.caption(t("c_cascade_note"))

# -- 2. V4 counterfactual ----------------------------------------------------------------
st.header(t("c_h_v4"))
st.caption(t("c_v4_howto"))
chosen = st.selectbox(t("c_window"), list(loaded), index=min(1, len(loaded) - 1), format_func=t)
cohort = loaded[chosen]
spokes = spoke_table(cohort)
if len(spokes):
    shown = spokes[spokes["n"] >= 5]
    fig = go.Figure(
        [
            go.Bar(name="V3", x=shown.index, y=shown["rate_v3_pct"]),
            go.Bar(name="V4", x=shown.index, y=shown["rate_v4_pct"]),
        ]
    )
    fig.update_layout(barmode="group", yaxis_title=t("c_chart_rate"), height=360)
    st.plotly_chart(fig, width="stretch")
    st.dataframe(
        spokes.rename(
            columns={
                "n": t("c_col_n"),
                "repaid_x": t("c_col_repaid_x"),
                "rate_v3_pct": t("c_col_rate_v3"),
                "rate_v4_pct": t("c_col_rate_v4"),
                "worse_share": t("c_col_worse"),
            }
        ).round(2),
        height=420,
    )
    reg = regime_counts(cohort)
    st.write(
        t(
            "c_regime",
            better=f"{reg.get('v4_better', 0):,}",
            worse=f"{reg.get('v4_worse', 0):,}",
            dep=f"{reg.get('parameter_dependent', 0):,}",
        )
    )

    # -- 3. Safety afterwards ------------------------------------------------------------
    st.header(t("c_h_after"))
    st.caption(t("c_after_howto"))
    after = hf_after_table(cohort)
    if len(after):
        st.dataframe(
            after.rename(
                columns={
                    "n": t("c_col_n"),
                    "closed_pct": t("c_col_closed"),
                    "median_hf": t("c_col_median_hf"),
                    "p10_hf": t("c_col_p10_hf"),
                    "still_below_1_pct": t("c_col_unsafe"),
                }
            ).rename_axis(t("c_col_scenario")),
            height=420,
        )

# -- 4. Rescue cost ----------------------------------------------------------------------
rescues = {key: _rescue(file) for key, _, file in WINDOWS}
if any(rescues.values()):
    st.header(t("c_h_rescue"))
    st.caption(t("c_rescue_howto"))
    rows = {}
    for key, r in rescues.items():
        if r is None:
            continue
        share = r["loss_exceeds_capital_share"]
        rows[t(key)] = {
            t("c_rescue_median"): pct(r["top_up_pct_median"], 2),
            t("c_rescue_p90"): pct(r["top_up_pct_p90"], 2),
            t("c_rescue_hf_hi"): pct(r["by_hf"]["0.99-1.0"]["median_pct"], 2),
            t("c_rescue_hf_lo"): pct(r["by_hf"]["<0.95"]["median_pct"], 1),
            t("c_rescue_share"): "-" if share is None else f"{share:.0%}",
            t("c_rescue_hopeless"): f"{r['hopeless']}",
        }
    st.dataframe(pd.DataFrame(rows))

# -- 5. Real V4 --------------------------------------------------------------------------
real_path = DATA / "v4_real_analysis.json"
if real_path.exists():
    st.header(t("c_h_real"))
    real = v4_real_summary(real_path)
    control = loaded.get("c_win_control")
    v3q = v3_excess_ci(control) if control is not None else None
    lo, hi = real["excess_ci"]
    st.markdown(
        t(
            "c_real_body",
            n=real["n"],
            repaid=usd(real["repaid_usd"]),
            calm=real["calm"],
            deep=real["deep"],
            hf_after=f"{real['hf_after_median']:.3f}",
            unsafe=real["unsafe_again"],
            bonus=f"{real['bonus_median_pct']:.2f}",
            excess=f"{real['excess_pct']:.2f}",
            lo=f"{lo:.2f}",
            hi=f"{hi:.2f}",
            v3q=f"{v3q[0]:.2f}" if v3q else "-",
            v3lo=f"{v3q[1]:.2f}" if v3q else "-",
            v3hi=f"{v3q[2]:.2f}" if v3q else "-",
        ).replace("$", "\\$")
    )
    if v3q:
        overlap = lo <= v3q[2] and v3q[1] <= hi
        st.info(t("c_real_overlap" if overlap else "c_real_differ"))
    st.caption(t("c_real_caveat"))
