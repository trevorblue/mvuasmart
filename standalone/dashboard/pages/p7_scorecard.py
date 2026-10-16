"""Page 7: Scorecard. PUBLIC.

docs/ORACLE_APEX.md, page 7:
  "V_SCORECARD, V_CALIBRATION - Hit rate, false alarms, avg warning time (headline),
   calibration chart; page auth = *public*"

Public is the interesting part. This page is the one a judge, an insurer or a farmer can
open without an account, which means it is the page with the strongest reason to flatter
and the strongest reason not to. So it carries the alerts that failed next to the ones
that passed, and it says which numbers have no evidence behind them yet.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import q

st.title("How good is it, really")
st.caption("Public. Every number here is reproducible from the repository.")

# ---------------------------------------------------------------------------
# What was measured. This table is the honest core of the whole project: it is one row
# per alert type with the validation text written when the test was run, not a summary
# composed afterwards.
# ---------------------------------------------------------------------------
st.subheader("What was measured, and what was not")

val = q("""SELECT alert_type, model_version, validation,
                  COUNT(*) AS rows,
                  COUNT(confidence_pct) AS rows_with_a_real_confidence
             FROM risk_scores
            WHERE is_replay = FALSE AND COALESCE(is_demo, FALSE) = FALSE
            GROUP BY alert_type, model_version, validation
            ORDER BY alert_type""")

if val.empty:
    st.info("Nothing scored yet.")
else:
    val["status"] = val.validation.fillna("").str.startswith("validated").map(
        {True: "validated", False: "NOT validated"})
    c = st.columns(3)
    c[0].metric("Alert types scored", len(val))
    c[1].metric("With a measured result", int((val.status == "validated").sum()))
    c[2].metric("Shipped unvalidated, and labelled", int((val.status != "validated").sum()))
    st.dataframe(
        val[["alert_type", "status", "validation", "rows",
             "rows_with_a_real_confidence", "model_version"]],
        width="stretch", hide_index=True,
        column_config={
            "validation": st.column_config.TextColumn("how it was proven", width="large"),
            "rows_with_a_real_confidence": st.column_config.NumberColumn(
                "rows with a real confidence",
                help="The rest are NULL on purpose. A probability already is the "
                     "uncertainty; a second invented number beside it is a liability."),
        })

st.divider()
st.subheader("The headline numbers")

# Hard-coded from the measured artefacts in data/models/artifacts/, each traceable to the
# script that produced it. They are not read from risk_scores because a scored row is a
# prediction, not a measurement of past performance.
proven = pd.DataFrame([
    {"alert": "A1 dry window", "measure": "ROC-AUC", "value": "0.948",
     "tested on": "leave-one-season-out, 9 seasons",
     "and on years it had never seen": "0.916"},
    {"alert": "A2 heavy rain 48h", "measure": "ROC-AUC", "value": "0.867",
     "tested on": "leave-one-season-out", "and on years it had never seen": "catches 52%"},
    {"alert": "A2 heavy rain 48h", "measure": "calibration gap", "value": "0.000",
     "tested on": "isotonic, fitted inside each fold",
     "and on years it had never seen": "-"},
    {"alert": "A4 field flood", "measure": "held-out floods beaten", "value": "3 of 3",
     "tested on": "2006 flood extent computed from raw reflectance",
     "and on years it had never seen": "yes, all 3"},
    {"alert": "B4 drought 48d", "measure": "beats climatology AND persistence",
     "value": "6 counties", "tested on": "leave-one-year-out",
     "and on years it had never seen": "El Nino and La Nina"},
    {"alert": "B1 river flood", "measure": "days of warning", "value": "9 vs 2",
     "tested on": "GloFAS reforecast, Tana at Garissa, April 2018",
     "and on years it had never seen": "1 event only"},
])
st.dataframe(proven, width="stretch", hide_index=True)

st.divider()
st.subheader("And the one that failed")

st.error("""
**B3, Rift Valley fever.** We wrote the test down first, then ran it against the 2018
Garissa outbreak, which the rule had never seen.

**It failed.** One day of warning instead of weeks. We published that rather than quietly
dropping the claim.

It was then rebuilt in two stages, and stage 2 is now structurally unable to tell a herder
to vaccinate without a vet-confirmed report on the ground. It also passed a true-negative
check: it stayed quiet through 2017, a season with no outbreak.
""", icon=":material/report:")

st.markdown("""
**Six bugs were found in our own system**, and each one had produced a plausible wrong
answer first:

1. a drought index that ranked wards by how **built-up** they were (correlation -0.773
   with the built-up fraction), caused by a 20-year greening trend
2. a flood rule whose "most at-risk" wards flooded **less** than average - 17.5% against
   a ward average of 18.5%
3. A2 reading the wrong 48-hour window: `gfs_d1` is today, so the window is d2+d3
4. a cholera parser attributing respiratory and Mpox paragraphs to cholera
5. counts written `3 939` read as `3`, then over-corrected into `577202`
6. C1 double-counting wards, so Mandera showed 60 of its 30
""")

st.divider()
st.subheader("Live scorecard")
st.caption("Fills in once alerts have been sent and outcomes recorded against them.")

card = q("""SELECT alert_type, period, alerts_sent, hits, false_alarms, avg_lead_days
              FROM v_scorecard ORDER BY period DESC, alert_type""")
if card.empty:
    st.info("Empty. No alert has been sent and graded yet, so there is nothing to score. "
            "It is empty because that is true, not because the query is broken - and an "
            "empty scorecard is more honest than a zero.")
else:
    st.dataframe(card, width="stretch", hide_index=True)

st.divider()
st.subheader("How honesty is enforced, in code rather than in slides")

st.markdown("""
| Rule | Where it lives | What happens if it is broken |
|---|---|---|
| No alert may use data published after its issue date | `ck_wfd_no_leakage` on `ward_features_daily` | the database **rejects the row** |
| Demo data may never produce a performance number | `ck_rs_demo_no_confidence` on `risk_scores` | the database **rejects the row** |
| A vaccination message needs ground confirmation | `v_rvf_decision` | ACT is **unreachable** without a confirmed report |
| The sealed test years cannot be read before predictions are hashed | `seasons.open_split(..., 'score')` | raises `SealedHoldout` |
| A confidence number is NULL unless it means something | `score_all_wards.py` | 284 of 475 rows are NULL |

The first two are not conventions. They are `CHECK` constraints: there is no code path,
including a manual `INSERT`, that can get round them.
""")
