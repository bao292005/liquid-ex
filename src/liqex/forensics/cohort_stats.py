"""Aggregate the per-liquidation cohort files (``data/cohort_<name>.jsonl``) into headline numbers.

Shared by ``scripts/cohort_report.py`` (printed) and the Streamlit Cohort page (charts), so both
show identical figures. Money is USD (Aave base currency has 8 decimals).

Two reading rules that the numbers depend on:

* V4 repays more debt per call than V3, so absolute losses are not comparable between the two. Use
  the bonus *rate* (bonus / debt repaid) and the repaid ratio.
* ``engine_exact == False`` rows are kept: each reproduces to the wei once the liquidator's ask is
  taken as uint256.max (a collateral-capped call). Rows repeated by the same user in the same block
  are dropped, because their pre-state is not block N-1.
"""

from __future__ import annotations

import json
import random
import statistics
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from liqex.engine.counterfactual import classify_regime

USD = 1e8


@dataclass(frozen=True)
class Cohort:
    name: str
    positions: pd.DataFrame
    """One row per analysed V3 liquidation."""
    spokes: pd.DataFrame
    """One row per (liquidation, V4 spoke) the collateral is listed on."""
    rows: int
    errors: int
    repeat_in_block: int
    engine_mismatch: int


def load(path: Path) -> Cohort:
    # json, not pd.read_json: a health factor with almost no debt left exceeds int64.
    with path.open() as fh:
        raw = pd.DataFrame([json.loads(line) for line in fh if line.strip()])
    for col in ("hf_after_v3", "hf_after_min"):
        if col in raw:
            raw[col] = pd.to_numeric(raw[col], errors="coerce").astype(float)
    errors = int(raw["error"].notna().sum()) if "error" in raw else 0
    ok = raw[raw["error"].isna()] if "error" in raw else raw
    repeat = int(ok["repeat_in_block"].sum())
    mismatch = int((~ok["engine_exact"].astype(bool)).sum())
    ok = ok[~ok["repeat_in_block"]].copy()
    ok["hf"] = ok["hf_pre"] / 1e18
    ok["excess_usd"] = ok["excess_collateral_base"] / USD
    ok["bonus_excess_usd"] = ok["excess_bonus_base"] / USD
    ok["repaid_usd"] = ok["v3_debt_repaid_base"] / USD

    spokes = [
        {
            "tx": r["tx"],
            "user": r["user"],
            "coll": r["coll"],
            "hf": r["hf"],
            "repaid_usd": r["repaid_usd"],
            **s,
        }
        for _, r in ok.iterrows()
        for s in r["v4"]
        if "skipped" not in s
    ]
    sp = pd.DataFrame(spokes)
    if len(sp):
        if "hf_after_v4" in sp:
            sp["hf_after_v4"] = pd.to_numeric(sp["hf_after_v4"], errors="coerce").astype(float)
        sp["delta_usd"] = sp["delta_base"] / USD
        sp["loss_v3_usd"] = sp["loss_v3_base"] / USD
        sp["loss_v4_usd"] = sp["loss_v4_base"] / USD
        sp["repaid_v4_usd"] = sp["debt_repaid_v4_base"] / USD
    return Cohort(path.stem.removeprefix("cohort_"), ok, sp, len(raw), errors, repeat, mismatch)


def v3_summary(c: Cohort) -> dict:
    ok = c.positions
    reach = ok[ok["min_reachable"].astype(bool)]
    over = reach[reach["over_ratio"] > 1.05]
    out = {
        "analysed": len(ok),
        "repaid_usd": float(ok["repaid_usd"].sum()),
        "over_n": len(over),
        "over_of": len(reach),
        "over_share": len(over) / max(len(reach), 1),
        "over_ratio_median": float(reach["over_ratio"].median()),
        "over_ratio_p90": float(reach["over_ratio"].quantile(0.9)),
        "excess_collateral_usd": float(ok["excess_usd"].sum()),
        "excess_bonus_usd": float(ok["bonus_excess_usd"].sum()),
        "hf_median": float(ok["hf"].median()),
        "hf_below_95_share": float((ok["hf"] < 0.95).mean()),
    }
    out["excess_bonus_rate"] = out["excess_bonus_usd"] / out["repaid_usd"]
    if "hf_after_v3" in ok:
        out["hf_after_median"] = float(ok["hf_after_v3"].dropna().median() / 1e18)
        out["closed_share"] = float(ok["hf_after_v3"].isna().mean())
        out["still_below_1_share"] = float((ok["hf_after_v3"] < 1e18).mean())
    return out


def spoke_table(c: Cohort) -> pd.DataFrame:
    """Per V4 spoke/collateral: bonus rate under V3 and V4, and how much more V4 repays."""
    sp = c.spokes
    if not len(sp):
        return pd.DataFrame()
    g = sp.groupby("spoke").agg(
        n=("delta_usd", "size"),
        repaid_v3=("repaid_usd", "sum"),
        repaid_v4=("repaid_v4_usd", "sum"),
        bonus_v3=("loss_v3_usd", "sum"),
        bonus_v4=("loss_v4_usd", "sum"),
        worse_share=("delta_usd", lambda s: (s < 0).mean()),
    )
    g["repaid_x"] = g["repaid_v4"] / g["repaid_v3"]
    g["rate_v3_pct"] = 100 * g["bonus_v3"] / g["repaid_v3"]
    g["rate_v4_pct"] = 100 * g["bonus_v4"] / g["repaid_v4"]
    return g[["n", "repaid_x", "rate_v3_pct", "rate_v4_pct", "worse_share"]]


def _hf_row(s: pd.Series) -> dict:
    """Health factor after liquidation; NaN means no debt left (position closed out)."""
    have = s.notna()
    left = s[have].astype(float) / 1e18
    return {
        "n": len(s),
        "closed_pct": round(100 * (~have).mean(), 1),
        "median_hf": round(left.median(), 3) if len(left) else None,
        "p10_hf": round(left.quantile(0.1), 3) if len(left) else None,
        "still_below_1_pct": round(100 * (left < 1.0).sum() / len(s), 1),
    }


def hf_after_table(c: Cohort) -> pd.DataFrame:
    ok, sp = c.positions, c.spokes
    if "hf_after_v3" not in ok or not len(sp) or "hf_after_v4" not in sp:
        return pd.DataFrame()
    rows = {"V3 actual": _hf_row(ok["hf_after_v3"]), "V3 minimum": _hf_row(ok["hf_after_min"])}
    for spoke, g in sp.groupby("spoke"):
        rows[f"V4 {spoke}"] = _hf_row(g["hf_after_v4"])
    return pd.DataFrame(rows).T


def regime_counts(c: Cohort) -> dict[str, int]:
    """Per position: does V4 look better, worse, or does it depend on the spoke?"""
    if not len(c.spokes):
        return {}
    pos = c.spokes.groupby(["tx", "user"])["delta_base"].apply(lambda d: classify_regime(list(d)))
    return {str(k): int(v) for k, v in pos.value_counts().items()}


def rescue_summary(path: Path) -> dict:
    """Cheapest top-up that would have avoided each liquidation (``scripts/rescue_cost.py``).

    A top-up is capital the borrower keeps owning; the bonus is value lost. The two are not a cost
    comparison. "Hopeless" rows (top-up larger than the whole debt) are counted but left out.
    """
    with path.open() as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    ok = [r for r in rows if "error" not in r and not r["repeat_in_block"]]
    live = [r for r in ok if r["hf_pre"] < 1.0 and r["top_up_base"] is not None]
    hopeless = [r for r in live if r["top_up_base"] > r["debt_base"]]
    kept = [r for r in live if r["top_up_base"] <= r["debt_base"]]
    pct = pd.Series([100 * r["top_up_base"] / r["collateral_base"] for r in kept])
    ratio = [r["top_up_base"] / r["bonus_base"] for r in kept if r["bonus_base"] > 0]
    buckets = {}
    for label, lo, hi in [("<0.95", 0, 0.95), ("0.95-0.99", 0.95, 0.99), ("0.99-1.0", 0.99, 1.0)]:
        g = [100 * r["top_up_base"] / r["collateral_base"] for r in kept if lo <= r["hf_pre"] < hi]
        buckets[label] = {"n": len(g), "median_pct": float(pd.Series(g).median()) if g else None}
    return {
        "analysed": len(ok),
        "kept": len(kept),
        "hopeless": len(hopeless),
        "top_up_pct_median": float(pct.median()) if len(pct) else None,
        "top_up_pct_p90": float(pct.quantile(0.9)) if len(pct) else None,
        "loss_exceeds_capital_share": (sum(x < 1 for x in ratio) / len(ratio)) if ratio else None,
        "liquidity_usd": sum(r["top_up_base"] for r in kept) / USD,
        "bonus_lost_usd": sum(r["bonus_base"] for r in kept) / USD,
        "by_hf": buckets,
    }


def excess_bonus_ci(
    pairs: list[tuple[float, float]], draws: int = 4000, seed: int = 7
) -> tuple[float, float, float]:
    """``(rate, low, high)`` of sum(excess bonus) / sum(debt repaid), in percent.

    ``pairs`` are ``(debt_repaid_usd, excess_bonus_usd)`` per liquidation. The interval is a
    percentile bootstrap (resampling liquidations) with a fixed seed, so the page is repeatable.
    """

    def rate(sample: list[tuple[float, float]]) -> float:
        return 100 * sum(e for _, e in sample) / sum(d for d, _ in sample)

    rng = random.Random(seed)
    boots = sorted(rate([rng.choice(pairs) for _ in pairs]) for _ in range(draws))
    return rate(pairs), boots[int(0.025 * draws)], boots[int(0.975 * draws)]


def v3_excess_ci(c: Cohort) -> tuple[float, float, float]:
    ok = c.positions
    return excess_bonus_ci(list(zip(ok["repaid_usd"], ok["bonus_excess_usd"], strict=True)))


def v4_real_summary(path: Path) -> dict:
    """Headline numbers for the real V4 liquidations (``scripts/v4_real.py`` output)."""
    rows = json.loads(path.read_text())
    after = [r["hf_after"] for r in rows if r["hf_after"] is not None]
    rate, lo, hi = excess_bonus_ci([(r["debt_usd"], r["excess_bonus_usd"]) for r in rows])
    return {
        "n": len(rows),
        "tx": len({r["tx"] for r in rows}),
        "repaid_usd": sum(r["debt_usd"] for r in rows),
        "calm": sum(0.99 <= r["hf_before"] < 1.0 for r in rows),
        "deep": sum(r["hf_before"] < 0.95 for r in rows),
        "hf_after_median": statistics.median(after),
        "unsafe_again": sum(x < 1.0 for x in after),
        "closed": len(rows) - len(after),
        "bonus_median_pct": 100 * statistics.median(r["realized_bonus_rate"] for r in rows),
        "excess_pct": rate,
        "excess_ci": (lo, hi),
    }
