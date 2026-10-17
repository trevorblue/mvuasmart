"""Page 6: Drought and grazing. For NDMA and the drought committees.

docs/ORACLE_APEX.md, page 6:
  "V_DROUGHT_GRAZING - VCI3M line chart, options with herd caps"

Two different things live on this page and keeping them apart is the whole point:

  B4      the FORECAST, 48 days ahead, with a calibrated probability. This is the one
          that beat both climatology and persistence in six counties, in an El Nino year
          and in a La Nina year.
  B4_OBS  what the vegetation is doing TODAY, measured. VCI3M against NDMA's published
          threshold of 35. No probability, because an observation has no uncertainty to
          calibrate - it is a measurement.

Showing them in one column would let a measurement borrow a forecast's validation, so
they are separate tabs with separate wording.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import freshness_banner, latest_score_date, q, risk_table, ward_map

st.title("Drought and grazing")
st.caption("Seven weeks of warning, and what the grass is doing right now.")
freshness_banner()

d = latest_score_date()
fc_tab, now_tab, graze_tab = st.tabs(
    ["B4 - forecast, 48 days", "B4_OBS - measured today", "Grazing options"])

with fc_tab:
    st.markdown("**The forecast.** 48 days ahead, calibrated, and the only drought number "
                "here with a probability attached.")
    st.success("**Validated.** Beats both climatology and persistence in 6 counties, in "
               "El Nino years and La Nina years. ONI (the ocean index) was tested and "
               "REMOVED: it did not improve the forecast, and the ablation table is in "
               "data/models/drought_forecast.py.", icon=":material/check_circle:")

    b4 = q("""SELECT ward_id, ward_name, county, lat, lon, boundary_geojson,
                     alert_type, alert_name, probability, confidence_pct,
                     confidence_basis, decision, validation, is_demo
                FROM v_ward_risk_map
               WHERE alert_type = 'B4' AND score_date = :d
                 AND COALESCE(is_demo, FALSE) = FALSE""", {"d": d})
    if b4.empty:
        st.info("No B4 rows for this date.")
    else:
        c = st.columns(4)
        c[0].metric("Wards", int(b4.ward_id.nunique()))
        c[1].metric("At ACT", int((b4.decision == "ACT").sum()))
        c[2].metric("At WATCH", int((b4.decision == "WATCH").sum()))
        c[3].metric("Lead time", "48 days")
        ward_map(b4, height=520, key="p61")
        st.caption("The confidence column here is the blend weight chosen for that "
                   "county: how much of the forecast is model and how much is "
                   "persistence. That is a real measured quantity, so it is shown.")
        risk_table(b4)

with now_tab:
    st.markdown("**Measured, not forecast.** VCI3M from satellite, against NDMA's own "
                "drought threshold of 35.")
    st.info("No probability on this tab, deliberately. This is an observation. A "
            "measurement does not have a probability, and attaching one would make it "
            "look like a prediction that had been validated. The threshold of 35 is "
            "NDMA's, published, not ours.", icon=":material/info:")

    # Every column is qualified. v_ward_risk_map and risk_scores share ward_id,
    # alert_type, probability and more, so an unqualified name here is an ambiguous
    # column error rather than a guess.
    #
    # raw_score is what carries VCI3M: the view deliberately does not expose it, because
    # for every other alert type raw_score is a pre-calibration logit and showing it
    # beside a calibrated probability would invite reading the wrong one.
    obs = q("""SELECT v.ward_id, v.ward_name, v.county, v.lat, v.lon,
                      v.boundary_geojson, v.alert_type, v.alert_name,
                      r.raw_score AS vci3m, v.probability, v.confidence_pct,
                      v.confidence_basis, v.decision, v.validation, v.is_demo
                 FROM v_ward_risk_map v
                 JOIN risk_scores r ON r.score_id = v.score_id
                WHERE v.alert_type = 'B4_OBS' AND v.score_date = :d
                  AND COALESCE(v.is_demo, FALSE) = FALSE""", {"d": d})
    if obs.empty:
        st.info("No B4_OBS rows for this date.")
    else:
        vci = pd.to_numeric(obs["vci3m"], errors="coerce")
        c = st.columns(4)
        c[0].metric("Wards measured", int(obs.ward_id.nunique()))
        c[1].metric("Below 35 (drought)", int((vci < 35).sum()))
        c[2].metric("Lowest VCI3M", f"{vci.min():.1f}" if vci.notna().any() else "n/a")
        c[3].metric("Median VCI3M", f"{vci.median():.1f}" if vci.notna().any() else "n/a")
        ward_map(obs, height=520, key="p62")
        st.dataframe(
            obs[["county", "ward_name", "vci3m", "decision"]].sort_values("vci3m"),
            width="stretch", hide_index=True,
            column_config={"vci3m": st.column_config.ProgressColumn(
                "VCI3M (below 35 = drought)", min_value=0.0, max_value=100.0,
                format="%.1f")})

    with st.expander("Why this index had to be detrended"):
        st.markdown("""
The first version of this ranked wards by how **built-up** they were, not how dry. Its
correlation with the built-up fraction was **-0.773** - almost a straight line.

The cause was not the land-cover mask. Masking out non-vegetated pixels moved the number
from -0.644 to -0.641, which is nothing. The cause was a **20-year greening trend**: a
ward that has been getting greener for two decades looks fine against its own old
baseline, and a ward that has been built over looks parched.

Fitting and removing a per-ward seasonal and linear trend on the baseline years only
brought the correlation to **-0.189**. `detrend_ndvi()` in
`data/models/drought_status.py`.
""")

with graze_tab:
    graze = q("""SELECT g.option_id, w.county, w.ward_name, g.area_name, g.score,
                        g.weekly_tlu_cap, g.tlu_assigned, g.week_start
                   FROM grazing_options g JOIN wards w ON w.ward_id = g.ward_id
                  ORDER BY g.week_start DESC, g.score DESC""")
    if graze.empty:
        st.info("No grazing options are registered.\n\n"
                "This is empty because the table is empty. Grazing options come from the "
                "county livestock office and the ward committees: an area name, a weekly "
                "cap in TLU, and which ward it serves. A cap matters because sending "
                "every herd to the same remaining pasture destroys it - which is the "
                "failure this table exists to prevent.")
        st.caption("TLU is a tropical livestock unit: cattle 0.7, sheep or goat 0.1, "
                   "camel 1.0. It lets mixed herds be compared on one scale.")
    else:
        st.dataframe(graze, width="stretch", hide_index=True,
                     column_config={"weekly_tlu_cap": st.column_config.NumberColumn(
                         "weekly cap (TLU)")})
        over = graze[pd.to_numeric(graze.tlu_assigned, errors="coerce")
                     > pd.to_numeric(graze.weekly_tlu_cap, errors="coerce")]
        if not over.empty:
            st.error(f"{len(over)} grazing area(s) are over their weekly cap.")
