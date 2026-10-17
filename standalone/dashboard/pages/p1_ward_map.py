"""Page 1: the ward risk map. The home page, for all officers.

docs/ORACLE_APEX.md, page 1: a polygon map layer coloured by decision, with select lists
for service and alert type and a date picker.

Laid out so the answer arrives before the detail: four figures, then the map at full
width, then the chart that shows where the risk is concentrated, then the list. A table of
196 rows cannot show that one county carries most of the risk; a stacked bar does it in a
glance, which is the only reason to draw a chart instead of listing rows.
"""
from __future__ import annotations

import streamlit as st

from common import (DECISION_COLOUR, decision_bar, freshness_banner, kpi,
                    probability_hist, q, risk_table, sidebar_filters, ward_map,
                    where_clause)

st.title("Ward risk map")
freshness_banner()

f = sidebar_filters("p1")
where, params = where_clause(f)

rows = q(f"""
    SELECT DISTINCT ON (ward_id, alert_type)
           ward_id, ward_name, county, lat, lon, boundary_geojson, area_km2,
           service, alert_type, alert_name, hazard, score_date, probability,
           confidence_pct, confidence_basis, decision, abstain_reason,
           model_version, validation, is_demo
      FROM v_ward_risk_map
     WHERE {where}
     ORDER BY ward_id, alert_type, score_date DESC""", params)

if rows.empty:
    st.info("No scored rows match these filters. Widen the date or the county in the "
            "sidebar.")
    st.stop()

act = int((rows.decision == "ACT").sum())
watch = int((rows.decision == "WATCH").sum())
wards = int(rows.ward_id.nunique())
counties = int(rows.county.nunique())

kpi([
    ("Needs action now", f"{act}", "ward-alerts at ACT", DECISION_COLOUR["ACT"]),
    ("Get ready", f"{watch}", "ward-alerts at WATCH", DECISION_COLOUR["WATCH"]),
    ("Wards covered", f"{wards}", f"across {counties} counties", "#1B7F4B"),
    ("Alert types live", f"{int(rows.alert_type.nunique())}",
     f"of 13 defined", "#2E7D32"),
])

st.write("")

# One ward can hold several decisions at once, and the map can only paint one colour. It
# paints the worst, which is also the only honest choice: a ward at ACT for floods is not
# quiet because its drought alert is.
rank = {"ACT": 0, "WATCH": 1, "ABSTAIN": 2, "NONE": 3}
if f.get("alert_type"):
    to_draw = rows
    st.caption(f"Showing **{f['alert_type']}** only.")
else:
    to_draw = (rows.assign(_r=rows.decision.map(rank).fillna(9))
                   .sort_values("_r").drop_duplicates("ward_id").drop(columns="_r"))
    st.caption("Each ward is painted by its **most urgent** alert. Pick one alert in the "
               "sidebar to see that one on its own.")

ward_map(to_draw, height=600, key="p11")

st.divider()

c1, c2 = st.columns([3, 2], gap="large")
with c1:
    st.markdown("##### Where the risk sits")
    decision_bar(to_draw, by="county", height=280)
    st.caption("One bar per county, split by decision. Sorted by how many wards are "
               "scored, so a tall mostly-green bar means wide coverage and a quiet week.")
with c2:
    st.markdown("##### How the probabilities are spread")
    probability_hist(rows, height=280)
    st.caption("If every ward scored the same, the model would not be discriminating and "
               "the map would be a flat colour. A spread means it is separating wards.")

st.divider()
acting = rows[rows.decision.isin(["ACT", "WATCH"])].sort_values(
    ["decision", "probability"], ascending=[True, False])
if acting.empty:
    st.success("No ward is at ACT or WATCH under these filters. Most days that is the "
               "right answer.")
else:
    st.markdown(f"##### {len(acting)} alert(s) live")
    risk_table(acting)

with st.expander(f"Every scored row ({len(rows)}), including the quiet ones"):
    risk_table(rows)

ab = rows[rows.decision == "ABSTAIN"]
if not ab.empty:
    with st.expander(f"{len(ab)} ward(s) abstaining, and why"):
        risk_table(ab, ["county", "ward_name", "alert_type", "abstain_reason"])
