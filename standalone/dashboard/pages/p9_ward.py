"""Page 11 in the spec's spirit: one ward, everything about it.

The APEX app had a "Ward Risk" page beside the map. This is it: pick a ward, see every
alert type for it, what the models were looking at, and who is subscribed there.

It exists because the map answers "where" and a table answers "how many", but an officer
on the phone to one chief needs "what is happening in Kiplombe, and why".
"""
from __future__ import annotations

import streamlit as st

from common import freshness_banner, q, ward_map

st.title("One ward, in detail")
freshness_banner()

wards = q("""SELECT w.ward_id, w.ward_name, w.county,
                    (SELECT COUNT(*) FROM risk_scores r
                      WHERE r.ward_id = w.ward_id AND r.decision IN ('ACT','WATCH')
                        AND r.is_replay = FALSE) AS live
               FROM wards w ORDER BY w.county, w.ward_name""")
if wards.empty:
    st.error("No wards loaded. Run: python standalone/db/load_data.py")
    st.stop()

county = st.sidebar.selectbox("County", ["All"] + sorted(wards.county.unique().tolist()))
pool = wards if county == "All" else wards[wards.county == county]

pick = st.selectbox(
    "Ward", pool.ward_id.tolist(),
    format_func=lambda i: (
        f"{pool.loc[pool.ward_id == i, 'ward_name'].iloc[0]} "
        f"({pool.loc[pool.ward_id == i, 'county'].iloc[0]})"
        + (f"  -  {int(pool.loc[pool.ward_id == i, 'live'].iloc[0])} live"
           if pool.loc[pool.ward_id == i, 'live'].iloc[0] else "")))

info = q("""SELECT ward_id, ward_name, county, centroid_lat, centroid_lon, area_km2,
                   (boundary IS NOT NULL) AS has_outline
              FROM wards WHERE ward_id = :w""", {"w": int(pick)})
r0 = info.iloc[0]
c = st.columns(4)
c[0].metric("Ward", r0.ward_name)
c[1].metric("County", r0.county)
c[2].metric("Area", f"{float(r0.area_km2):,.0f} km2" if r0.area_km2 else "n/a")
c[3].metric("Outline on the map", "yes" if r0.has_outline else "no")

# Newest row per alert type. DISTINCT ON needs the ORDER BY to lead with the same keys.
detail = q("""SELECT DISTINCT ON (alert_type)
                     ward_id, ward_name, county, lat, lon, boundary_geojson,
                     alert_type, alert_name, service, decision, probability,
                     confidence_pct, confidence_basis, abstain_reason,
                     model_version, validation, score_date, is_demo
                FROM v_ward_risk_map
               WHERE ward_id = :w AND COALESCE(is_demo, FALSE) = FALSE
               ORDER BY alert_type, score_date DESC""", {"w": int(pick)})

if detail.empty:
    st.info("This ward has no scored rows. The herder counties only carry the alerts "
            "their data supports - there is no forecast training data outside Uasin "
            "Gishu, so A1 and A2 do not exist there.")
else:
    ward_map(detail.head(1), height=420, key="p91")
    st.subheader("Every alert for this ward")
    st.dataframe(
        detail[["alert_type", "alert_name", "service", "decision", "probability",
                "confidence_pct", "confidence_basis", "validation", "score_date"]],
        width="stretch", hide_index=True,
        column_config={
            "probability": st.column_config.ProgressColumn(
                "probability", min_value=0.0, max_value=1.0, format="%.3f"),
            "confidence_pct": st.column_config.NumberColumn("confidence"),
            "validation": st.column_config.TextColumn("how it was proven", width="large"),
        })

st.divider()
st.subheader("What the models were looking at")

feats = q("""SELECT feature_date, available_date, rain_1d_mm, rain_7d_mm, rain_30d_mm,
                    gfs_rain_d1_mm, gfs_rain_d2_mm, gfs_rain_d3_mm,
                    soil_moist_top, rh_mean_pct, ndvi, vci3m, flood_extent_pct
               FROM ward_features_daily
              WHERE ward_id = :w AND available_date <= CURRENT_DATE
              ORDER BY feature_date DESC LIMIT 60""", {"w": int(pick)})

if feats.empty:
    st.info("No feature rows for this ward yet.\n\n"
            "The scores above came from the CSV the model exporter wrote, which is how "
            "the demo data was loaded. The feature table fills once the Earth Engine "
            "export runs: `python data/pipelines/04_ee_export.py --county <name>`.")
else:
    st.caption("`available_date` is the first day a value could have been known. A row "
               "where it precedes `feature_date` cannot exist - the database rejects it.")
    st.dataframe(feats, width="stretch", hide_index=True)
    num = [c for c in ("rain_7d_mm", "ndvi", "vci3m", "soil_moist_top") if c in feats]
    if num:
        st.line_chart(feats.set_index("feature_date")[num].astype(float))

st.divider()
st.subheader("Who would hear about it")

subs = q("""SELECT s.subscriber_id, s.role, s.preferred_lang, s.status,
                   (s.consent_at IS NOT NULL) AS consented,
                   c.coop_name
              FROM subscribers s LEFT JOIN cooperatives c ON c.coop_id = s.coop_id
             WHERE s.ward_id = :w ORDER BY s.subscriber_id""", {"w": int(pick)})
if subs.empty:
    st.info("Nobody is registered in this ward, so no alert here reaches anyone. "
            "Registration happens through the USSD menu.")
else:
    c = st.columns(3)
    c[0].metric("Subscribers", len(subs))
    c[1].metric("Consented", int(subs.consented.sum()),
                help="v_alert_audience requires consent. Without it, nothing is sent.")
    c[2].metric("Swahili / English",
                f"{int((subs.preferred_lang == 'sw').sum())} / "
                f"{int((subs.preferred_lang == 'en').sum())}")
    # No phone numbers on this page: it is shown in demos, and a ward with three
    # subscribers makes a phone number personally identifying.
    st.dataframe(subs, width="stretch", hide_index=True)
