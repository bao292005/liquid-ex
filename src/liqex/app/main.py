"""Liquidation Explainer - entry point. Run: ``streamlit run src/liqex/app/main.py``."""

import streamlit as st

from liqex.app.i18n import language_selector, t

st.set_page_config(page_title="Liquidation Explainer", layout="wide")
language_selector()
st.title(t("app_title"))
st.markdown(t("app_intro"))

st.header(t("primer_h"))
for step in range(1, 8):
    st.subheader(t(f"p{step}_title"))
    st.markdown(t(f"p{step}_body"))

st.header(t("glossary_h"))
st.markdown(t("glossary"))
