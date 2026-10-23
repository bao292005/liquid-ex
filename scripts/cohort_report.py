"""Print the Phase 3 headline numbers for ``data/cohort_<name>.jsonl``.

Usage: ``uv run python scripts/cohort_report.py [name ...]`` (default: all cohorts found).
All aggregation lives in ``liqex.forensics.cohort_stats`` (shared with the Streamlit page).
"""

from __future__ import annotations

import sys
from pathlib import Path

from liqex.forensics.cohort_stats import (
    hf_after_table,
    load,
    regime_counts,
    spoke_table,
    v3_summary,
)

DATA = Path(__file__).resolve().parents[1] / "data"


def report(name: str) -> None:
    c = load(DATA / f"cohort_{name}.jsonl")
    print(f"\n=== {name} ===")
    print(
        f"rows {c.rows}  errors {c.errors}  repeat-in-block {c.repeat_in_block}"
        f"  exact-ask-replay-differs {c.engine_mismatch}  analysed {len(c.positions)}"
    )
    if not len(c.positions):
        return
    s = v3_summary(c)
    print(
        f"V3: repaid ${s['repaid_usd']:,.0f}; over-liquidated (>1.05x min) "
        f"{s['over_n']}/{s['over_of']} = {s['over_share']:.0%}"
    )
    print(f"    over_ratio median {s['over_ratio_median']:.2f}x  p90 {s['over_ratio_p90']:.2f}x")
    print(
        f"    excess collateral taken ${s['excess_collateral_usd']:,.0f}; of which excess bonus "
        f"${s['excess_bonus_usd']:,.0f} ({100 * s['excess_bonus_rate']:.2f}% of debt repaid)"
    )
    print(f"    HF at tx: median {s['hf_median']:.3f}; HF<0.95 share {s['hf_below_95_share']:.0%}")
    st = spoke_table(c)
    if not len(st):
        return
    print("V4 counterfactual per spoke. NOTE: V4 repays more debt per call, so absolute loss is")
    print("not comparable; read the bonus rate (loss / debt repaid) and the repaid ratio.")
    print(st.round(2).to_string())
    hf = hf_after_table(c)
    if len(hf):
        print(
            "health factor AFTER liquidation (closed = debt fully repaid; below_1 = unsafe again):"
        )
        print(hf.to_string())
    print("per-position regime across spokes:", regime_counts(c))


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(p.stem[7:] for p in DATA.glob("cohort_*.jsonl"))
    for n in names:
        report(n)
