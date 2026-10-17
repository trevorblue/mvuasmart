"""Page 2: Wet maize and the dryer planner. For agricultural officers, operators, co-ops.

docs/ORACLE_APEX.md, page 2:
  "V_WET_MAIZE_POINTS, V_DRYER_PLAN - Map points sized by wet bags; interactive grid of
   tomorrow's stops; button 'Plan tomorrow's routes'"

Points, not polygons, on this page - and that is the right call rather than an omission.
A dryer visits a collection point at a map pin, not a whole ward, so the thing being
placed on the map genuinely is a point. The ward shading stays underneath to show which
wards the rain is coming to.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import freshness_banner, latest_score_date, q, ward_map

st.title("Wet maize and dryers")
st.caption("Where grain is at risk, and which collection points a dryer should visit.")
freshness_banner()

d = latest_score_date()

# A2 is the alert this page exists for: heavy rain inside 48 hours, on maize that is
# drying in the open. Its threshold is 0.15, which is the operating point its measured
# 52% catch rate belongs to - not a round number chosen to look decisive.
a2 = q("""SELECT ward_id, ward_name, county, lat, lon, boundary_geojson,
                 alert_type, alert_name, probability, confidence_pct, confidence_basis,
                 decision, validation, is_demo
            FROM v_ward_risk_map
           WHERE alert_type = 'A2' AND score_date = :d
             AND COALESCE(is_demo, FALSE) = FALSE""", {"d": d})

c = st.columns(4)
c[0].metric("Wards scored for heavy rain", len(a2))
c[1].metric("At ACT", int((a2.decision == "ACT").sum()))
c[2].metric("At WATCH", int((a2.decision == "WATCH").sum()))
c[3].metric("Threshold", "0.15", help="The operating point A2's 52% catch rate was "
                                      "measured at.")

if not a2.empty:
    ward_map(a2, height=520, key="p21")

st.divider()
st.subheader("Collection points")

# `kind` is on collection_points, not on the view, so it is joined in rather than read
# off p. v_wet_maize_points exposes only what the map needs.
pts = q("""SELECT p.point_id, p.point_name, cp.kind, p.ward_id, p.lat, p.lon,
                  w.ward_name, w.county, p.wet_bags_3d, p.p_heavy_rain_48h
             FROM v_wet_maize_points p
             JOIN wards w ON w.ward_id = p.ward_id
             LEFT JOIN collection_points cp ON cp.point_id = p.point_id
            ORDER BY p.wet_bags_3d DESC NULLS LAST""")

if pts.empty:
    st.info("No collection points are registered yet, so there is nothing to route.\n\n"
            "This is empty because the table is empty, not because the query is broken. "
            "Collection points come from the county agricultural office: a name, a ward "
            "and a GPS point for each market, co-op store, school or depot where farmers "
            "bring grain. Insert them into `collection_points` and this page fills in.")
else:
    import pydeck as pdk
    live = pts.dropna(subset=["lat", "lon"]).copy()
    live["size"] = pd.to_numeric(live["wet_bags_3d"], errors="coerce").fillna(0) * 40 + 300
    st.pydeck_chart(pdk.Deck(
        layers=[pdk.Layer("ScatterplotLayer", live, pickable=True,
                          get_position=["lon", "lat"], get_radius="size",
                          get_fill_color=[211, 47, 47, 180])],
        initial_view_state=pdk.ViewState(latitude=float(live.lat.mean()),
                                         longitude=float(live.lon.mean()), zoom=8),
        map_style="road",
        tooltip={"text": "{point_name}\n{ward_name}\n{wet_bags_3d} wet bags in 3 days"}))
    st.dataframe(pts, width="stretch", hide_index=True)

st.divider()
st.subheader("A5: the booking plan")

plan_dates = q("SELECT DISTINCT plan_date FROM dryer_plan ORDER BY plan_date DESC")
if plan_dates.empty:
    st.info("No plan has been generated. Run:\n\n"
            "`python data/models/dryer_booking.py --county uasin_gishu`")
else:
    pd_pick = st.selectbox("Plan for", plan_dates["plan_date"].tolist())
    plan = q("""SELECT p.ward_id, w.ward_name, p.alert_type, p.probability,
                       p.site_name, p.distance_km, p.leave_home_by,
                       p.slot_start, p.slot_end, p.bags_allocated,
                       p.charge_kes_per_moisture_point AS kes_per_point,
                       p.intake_moisture_target_pct AS target_pct,
                       p.contact_phone, p.uses_demo_data, p.demo_fields
                  FROM dryer_plan p JOIN wards w ON w.ward_id = p.ward_id
                 WHERE p.plan_date = :d
                 ORDER BY p.slot_start, p.distance_km""", {"d": pd_pick})

    k = st.columns(4)
    k[0].metric("Wards booked", int(plan.ward_id.nunique()))
    k[1].metric("Bags allocated", f"{plan.bags_allocated.sum():,.0f}")
    k[2].metric("Sites used", int(plan.site_name.nunique()))
    k[3].metric("Rows using demo fields", int(plan.uses_demo_data.sum()))

    if plan.uses_demo_data.any():
        fields = sorted({f for s in plan.demo_fields.dropna() for f in s.split(";")})
        st.warning(
            "**Part of this plan rests on invented numbers, and here is exactly which "
            "part.** The sites are real and sourced. What is not published anywhere is "
            "their throughput, opening hours, phone number and exact coordinates, so "
            "those are filled from demo data:\n\n"
            + ", ".join(f"`{f}`" for f in fields)
            + "\n\nSo the *ordering* - which ward is most at risk and should go first - "
              "is real, because it comes from A2. The *timing and the capacity* are not. "
              "One phone call to NCPB Eldoret replaces all of it.",
            icon=":material/warning:")

    st.dataframe(
        plan.drop(columns=["demo_fields"]), width="stretch", hide_index=True,
        column_config={
            "probability": st.column_config.ProgressColumn(
                "A2 probability", min_value=0.0, max_value=1.0, format="%.3f"),
            "leave_home_by": st.column_config.TextColumn("leave home by"),
            "kes_per_point": st.column_config.NumberColumn("KES per moisture point"),
            "target_pct": st.column_config.NumberColumn("dry to %"),
            "uses_demo_data": st.column_config.CheckboxColumn("uses demo fields"),
        })
    st.caption("The charge is real: NCPB publishes 20 KES per moisture point removed, "
               "per 50 kg bag. 'Dry to 13.5%' is NCPB's own intake gate - and A3 advises "
               "13%, deliberately stricter than the number the buyer will accept.")

st.divider()
st.subheader("The dryer register")

dryers = q("""SELECT site_id, name, operator, county, ward_id, has_dryer, aflatoxin_lab,
                     tonnes_per_hour, operating_hours,
                     charge_kes_per_moisture_point AS kes_per_point,
                     max_accepted_moisture_pct AS max_moisture,
                     operator_phone, data_status, demo_fields, evidence
                FROM dryers ORDER BY site_id""")
if dryers.empty:
    st.info("No dryers registered. A5 allocates capacity, so it needs at least one "
            "site before its plan means anything.")
else:
    c = st.columns(3)
    c[0].metric("Documented sites", len(dryers))
    c[1].metric("With a working dryer", int((dryers.has_dryer == "yes").sum()))
    c[2].metric("With an aflatoxin lab", int(dryers.aflatoxin_lab.sum()))

    st.dataframe(
        dryers.drop(columns=["evidence"]), width="stretch", hide_index=True,
        column_config={
            "demo_fields": st.column_config.TextColumn(
                "fields that are invented", width="medium",
                help="Everything NOT listed here came from a cited source."),
            "data_status": st.column_config.TextColumn("how well confirmed"),
            "has_dryer": st.column_config.TextColumn("dryer?",
                help="'requested' means the county asked NCPB to install one and the "
                     "installation was never confirmed."),
        })

    with st.expander("The source for each site, quoted"):
        for _, r in dryers.iterrows():
            st.markdown(f"**{r['name']}** — `{r['data_status']}`")
            st.caption(r["evidence"] or "no source recorded")
            if r["demo_fields"]:
                st.caption(f"Invented fields: {r['demo_fields'].replace(';', ', ')}")
            st.divider()

st.caption("The allocation is data/models/dryer_booking.py. It is an allocation, not a "
           "risk score, so it has no probability of its own and never appears as a "
           "colour on the risk map.")
