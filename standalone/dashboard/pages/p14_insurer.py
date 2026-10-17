"""The buyer's view: insurers, lenders, millers.

This page exists because the commercial claim has to be checkable. "Index insurance is
priced on this number" is a sentence anyone can write. What an actuary needs is the
number itself, per ward, per day, with its calibration and its provenance - and the right
to see which alert types are not fit to price on.

So this page is deliberately unflattering. It sorts the alert types into what can be
priced and what cannot, and it puts the uncalibrated ones in a separate table with the
reason, rather than mixing everything into one list of probabilities that all look alike.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

from common import latest_score_date, q

ART = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..",
                                   "data", "models", "artifacts"))

st.title("For insurers, lenders and millers")
st.caption("The numbers you would price on, and the ones you must not.")

d = latest_score_date()

# ---------------------------------------------------------------------------
# What is priceable. Calibration is the dividing line, not accuracy: a model can rank
# wards well and still be wrong about the level, and a premium is set from the level.
# ---------------------------------------------------------------------------
st.subheader("What you can price on, and what you cannot")

PRICEABLE = {
    "A1": ("yes", "Calibrated, isotonic inside each fold. ROC-AUC 0.916 on two sealed "
                  "seasons, calibration gap 0.007."),
    "A2": ("yes", "Calibrated. Calibration gap 0.000 in cross-validation, 0.020 on the "
                  "sealed seasons. This is the sellable property."),
    "B4": ("yes", "Calibrated, and beats BOTH climatology and persistence in 6 counties, "
                  "in El Nino and La Nina."),
    "A4": ("ranking only", "The ward ordering is validated on 3 held-out floods. There is "
                           "no calibrated level, so it supports deciding WHERE, not "
                           "pricing HOW MUCH."),
    "B2": ("ranking only", "Same rule as A4 without the cropland mask. No sub-daily "
                           "rainfall ground truth exists, so the flash-flood trigger is "
                           "untested."),
    "A3": ("rule, not a probability", "The Henderson equation with published ASABE "
                                      "constants. Deterministic; no distribution to "
                                      "price against."),
    "B1": ("NO", "Never tested against an observed flood. The 9-day lead time is measured "
                 "on ONE event."),
    "B3": ("NO", "Failed its own 2018 test. Capped at WATCH and cannot reach ACT without "
                 "a vet-confirmed report."),
    "B4_OBS": ("NO", "An observation of today, not a forecast. No probability exists."),
    "C1": ("NO", "Uncalibrated index. The only outcome available is reported cases, which "
                 "measure surveillance capacity as much as disease."),
    "C2": ("NO", "Routing rule that follows B3."),
    "C3": ("NO", "Routing rule that follows A3."),
    "A5": ("NO", "An allocation, not a risk score."),
}

have = q("""SELECT alert_type, COUNT(*) AS rows, COUNT(DISTINCT ward_id) AS wards,
                   COUNT(probability) AS rows_with_probability,
                   ROUND(AVG(probability), 4) AS mean_probability,
                   MAX(validation) AS validation
              FROM risk_scores
             WHERE is_replay = FALSE AND COALESCE(is_demo, FALSE) = FALSE
             GROUP BY alert_type ORDER BY alert_type""")

if have.empty:
    st.info("Nothing scored.")
    st.stop()

have["priceable"] = have.alert_type.map(lambda t: PRICEABLE.get(t, ("?", ""))[0])
have["why"] = have.alert_type.map(lambda t: PRICEABLE.get(t, ("", "?"))[1])

yes = have[have.priceable == "yes"]
rank = have[have.priceable == "ranking only"]
no = have[~have.priceable.isin(["yes", "ranking only"])]

k = st.columns(3)
k[0].metric("Priceable today", len(yes))
k[1].metric("Ranking only", len(rank))
k[2].metric("Not fit to price on", len(no))

st.markdown("#### Calibrated, and priceable")
if yes.empty:
    st.info("None.")
else:
    st.dataframe(yes[["alert_type", "wards", "rows", "mean_probability", "why"]],
                 width="stretch", hide_index=True,
                 column_config={"why": st.column_config.TextColumn(
                     "the evidence", width="large")})

st.markdown("#### Ranking only — use for targeting, not for premium")
if not rank.empty:
    st.dataframe(rank[["alert_type", "wards", "rows", "why"]],
                 width="stretch", hide_index=True,
                 column_config={"why": st.column_config.TextColumn(
                     "the limit", width="large")})

st.markdown("#### Not fit to price on, and why")
st.dataframe(no[["alert_type", "wards", "rows", "rows_with_probability", "why"]],
             width="stretch", hide_index=True,
             column_config={"why": st.column_config.TextColumn("the reason",
                                                               width="large"),
                            "rows_with_probability": st.column_config.NumberColumn(
                                "rows carrying a probability")})

st.info("""
**Why calibration and not accuracy is the dividing line.** A model can rank wards
correctly and still be wrong about the level - it might say 40% whenever the true rate is
15%. Ranking is enough to decide where to send a loss adjuster. A premium is set from the
level, so it needs the level to be right. That is what the calibration gap measures, and
it is why A2 appears here on a gap of 0.000 rather than on its ROC-AUC.
""", icon=":material/calculate:")

st.divider()
st.subheader("The calibration evidence, from the sealed seasons")

try:
    with open(os.path.join(ART, "holdout_result_uasin_gishu.json"), encoding="utf-8") as fh:
        hr = json.load(fh)
    rows = []
    for code, r in hr.get("results", {}).items():
        rows.append({"alert": code,
                     "ward-days": r.get("n"),
                     "it promised (mean probability)": round(
                         (r.get("base_rate") or 0) + (r.get("calibration_gap") or 0), 4),
                     "it happened (base rate)": r.get("base_rate"),
                     "calibration gap": r.get("calibration_gap"),
                     "ROC-AUC": r.get("roc_auc"),
                     "Brier skill vs climatology": r.get("brier_skill_score")})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption(f"Measured on Uasin Gishu 2019 and 2021, sealed from the start of the "
               f"project and opened once, at commit `{hr.get('commit')}`. The predictions "
               f"were SHA-256 hashed before the answers were read - see the Proof page.")
except (OSError, ValueError):
    st.caption("Holdout artefact not found.")

st.divider()
st.subheader("Today's ward-level probabilities, as you would consume them")

a = st.selectbox("Alert type", yes.alert_type.tolist() if not yes.empty
                 else have.alert_type.tolist())
feed = q("""SELECT ward_id, ward_name, county, score_date, alert_type, probability,
                   decision, confidence_pct, model_version, validation
              FROM v_ward_risk_map
             WHERE alert_type = :a AND score_date = :d
               AND COALESCE(is_demo, FALSE) = FALSE
             ORDER BY probability DESC NULLS LAST""", {"a": a, "d": d})
if feed.empty:
    st.info("No rows for that type on the latest date.")
else:
    st.dataframe(feed, width="stretch", hide_index=True,
                 column_config={"probability": st.column_config.ProgressColumn(
                     "probability", min_value=0.0, max_value=1.0, format="%.4f")})
    st.download_button(
        "Download this feed as CSV", feed.to_csv(index=False).encode(),
        file_name=f"ngao_{a}_{d}.csv", mime="text/csv")
    st.caption("The same rows are available from the API as "
               f"`GET /risk?alert_type={a}` - which is how a pricing system would take "
               "them daily rather than by hand.")

st.divider()
st.subheader("The unit economics, stated plainly")

st.markdown("""
| | |
|---|---|
| Marginal cost per ward per day | **one SQL query and one SMS** |
| Where the model runs | **inside the database**, as 38 coefficients and a lookup table |
| Servers to keep alive for scoring | **none** |
| Input data cost | **zero** — GFS, MODIS, CHIRPS, ERA5, GloFAS and WorldPop are open |
| SMS length | every one of the current alerts fits **one** 160-character segment |

The models export as coefficients rather than as a serialised object, which is why
scoring is a `SELECT` and why moving off Oracle onto PostgreSQL changed **no number at
all**. Cost base is fixed; revenue scales per ward, per county, per subscriber.
""")

st.warning("""
**What we would need from you to go further.** The calibration above is Uasin Gishu only,
because that is the one county with forecast training data. Pricing a product in Garissa
or Wajir needs either a longer forecast archive for those counties or a season of
observed outcomes. We would rather say that than show you a calibration curve fitted to
one county and labelled "Kenya".
""", icon=":material/handshake:")
