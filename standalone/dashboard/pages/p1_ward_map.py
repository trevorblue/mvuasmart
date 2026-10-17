"""Page 1: Ward risk map. The home page, for all officers.

docs/ORACLE_APEX.md, page 1:
  "Map region (polygon layer from boundary_geojson), select list P1_SERVICE =
   FARM/HERD/HEALTH, P1_ALERT_TYPE, date picker; colour by decision (Act red, Watch
   amber, Abstain grey + tooltip reason)"

All four of those are here. The map is filled ward polygons, not points, because a
herder needs to see which part of the ward is affected and a scatter of dots cannot
show that.
"""
from __future__ import annotations

import streamlit as st

from common import (freshness_banner, kpi_row, q, risk_table, sidebar_filters,
                    ward_map, where_clause)

st.title("Ward risk map")
st.caption("Where every alert stands today, by ward. Hover any ward for its numbers.")
freshness_banner()

f = sidebar_filters("p1")
where, params = where_clause(f)

# One row per ward per alert type. Without the DISTINCT ON a ward with four alert types
# is drawn four times on top of itself and the top one wins at random.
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
    st.info("No scored rows match these filters. Widen the date or the county.")
    st.stop()

kpi_row(rows)

# When no single alert type is chosen, one ward holds several decisions at once. The map
# can only paint one colour, so it paints the worst - which is also the only honest
# choice, because a ward at ACT for floods is not "quiet" because its drought alert is.
rank = {"ACT": 0, "WATCH": 1, "ABSTAIN": 2, "NONE": 3}
if f.get("alert_type"):
    to_draw = rows
    st.caption(f"Showing {f['alert_type']} only.")
else:
    to_draw = (rows.assign(_r=rows.decision.map(rank).fillna(9))
                   .sort_values("_r")
                   .drop_duplicates("ward_id")
                   .drop(columns="_r"))
    st.caption("No single alert chosen, so each ward is painted by its most urgent "
               "alert. Pick one alert in the sidebar to see that one on its own.")

ward_map(to_draw, key="p11")

st.divider()
acting = rows[rows.decision.isin(["ACT", "WATCH"])].sort_values(
    ["decision", "probability"], ascending=[True, False])
if acting.empty:
    st.success("No ward is at ACT or WATCH under these filters. That is a result, "
               "not a blank screen.")
else:
    st.subheader(f"{len(acting)} alert(s) live")
    risk_table(acting)

with st.expander("Every scored row, including the quiet ones"):
    risk_table(rows)

with st.expander("Wards that abstain, and why"):
    ab = rows[rows.decision == "ABSTAIN"]
    if ab.empty:
        st.caption("Nothing is abstaining under these filters.")
    else:
        risk_table(ab, ["county", "ward_name", "alert_type", "abstain_reason"])
