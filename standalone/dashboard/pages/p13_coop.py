"""The cooperative view. For a co-op manager, not an officer.

A cooperative is the unit that actually acts: it owns the store, it books the dryer, it
has the members' phone numbers and it can be held to a decision. So this page answers the
questions a manager asks, which are not the questions on a risk map:

  who of my members is covered, and who is not
  what is coming to my wards this week
  how many bags of mine are at risk
  what the dryer plan gives me, and on whose numbers

The gap this page exposes is the one that matters commercially: 6 of the 14 cooperatives
have no confirmed ward, so no member of theirs can receive anything at all.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import freshness_banner, latest_score_date, legend, q, risk_table, ward_map

st.title("Cooperative view")
st.caption("For a co-op manager: my wards, my members, my grain.")
freshness_banner()

coops = q("""SELECT c.coop_id, c.coop_name, c.short_name, c.county, c.sub_county,
                    c.ward_id, w.ward_name, c.location_basis, c.coop_type,
                    c.source_url, c.is_demo,
                    (SELECT COUNT(*) FROM subscribers s WHERE s.coop_id = c.coop_id)
                      AS members
               FROM cooperatives c LEFT JOIN wards w ON w.ward_id = c.ward_id
              ORDER BY c.county, c.coop_name""")

if coops.empty:
    st.info("No cooperatives loaded. Run: python standalone/db/load_data.py")
    st.stop()

k = st.columns(4)
k[0].metric("Cooperatives", len(coops))
k[1].metric("With a confirmed ward", int(coops.ward_id.notna().sum()))
k[2].metric("Awaiting county confirmation", int(coops.ward_id.isna().sum()))
k[3].metric("Registered members", int(coops.members.sum()))

if coops.ward_id.isna().any():
    missing = coops[coops.ward_id.isna()]
    st.warning(f"""
**{len(missing)} cooperative(s) have no confirmed ward, so their members cannot receive
anything.** The county pages name a sub-county and stop there, and we did not guess.

{", ".join(missing.short_name.fillna(missing.coop_name).tolist())}

A single call to each county co-operative officer fixes this, and it is the cheapest
improvement available to the whole system: it converts {int(len(missing))} real
organisations from unreachable to reachable without touching a model.
""", icon=":material/location_searching:")

pick = st.selectbox(
    "Cooperative", coops.coop_id.tolist(),
    format_func=lambda i: (
        f"{coops.loc[coops.coop_id == i, 'coop_name'].iloc[0]} "
        f"({coops.loc[coops.coop_id == i, 'county'].iloc[0]})"
        + ("" if pd.notna(coops.loc[coops.coop_id == i, 'ward_id'].iloc[0])
           else "  -  no ward yet")))
me = coops[coops.coop_id == pick].iloc[0]

with st.container(border=True):
    c = st.columns(4)
    c[0].metric("Members registered", int(me.members))
    c[1].metric("Ward", me.ward_name or "not confirmed")
    c[2].metric("Sub-county", me.sub_county or "-")
    c[3].metric("How located", me.location_basis or "-")
    st.caption({
        "STATED": "The county page states this location.",
        "INFERRED": "We matched the sub-county name to a ward of the same name. Plausible "
                    "and unconfirmed.",
        "CONFIRMED": "Confirmed directly with the cooperative or the county.",
    }.get(me.location_basis, ""))
    if me.source_url:
        st.markdown(f"[Where this cooperative came from]({me.source_url})")

st.divider()
st.subheader("What is coming to my ward")

d = latest_score_date()
if not me.ward_id:
    st.info("No ward confirmed, so there is nothing to show. See the warning above.")
else:
    # Qualified throughout: the view and risk_scores share ward_id, alert_type and more,
    # so an unqualified name is an ambiguous-column error rather than a guess.
    rows = q("""SELECT v.ward_id, v.ward_name, v.county, v.lat, v.lon,
                       v.boundary_geojson, v.alert_type, v.alert_name, v.service,
                       v.probability, v.confidence_pct, v.confidence_basis,
                       v.decision, v.abstain_reason, v.validation, v.model_version,
                       v.score_date, v.is_demo, rs.raw_score
                  FROM v_ward_risk_map v
                  LEFT JOIN risk_scores rs ON rs.score_id = v.score_id
                 WHERE v.ward_id = :w AND v.score_date = :d
                   AND COALESCE(v.is_demo, FALSE) = FALSE
                 ORDER BY CASE v.decision WHEN 'ACT' THEN 0 WHEN 'WATCH' THEN 1
                                          ELSE 2 END""",
             {"w": int(me.ward_id), "d": d})
    if rows.empty:
        st.info("No scored rows for this ward on the latest date.")
    else:
        live = rows[rows.decision.isin(["ACT", "WATCH"])]
        kk = st.columns(3)
        kk[0].metric("Alert types scored", int(rows.alert_type.nunique()))
        kk[1].metric("Live now", len(live))
        kk[2].metric("Quiet", len(rows) - len(live))
        ward_map(rows, height=520, key="coop")
        st.divider()
        risk_table(rows)

st.divider()
st.subheader("My members")

mem = q("""SELECT s.subscriber_id, s.role, s.preferred_lang, s.status,
                  (s.consent_at IS NOT NULL) AS consented, w.ward_name,
                  (SELECT COUNT(*) FROM messages m WHERE m.phone = s.phone
                    AND m.direction = 'OUT') AS messages_received
             FROM subscribers s LEFT JOIN wards w ON w.ward_id = s.ward_id
            WHERE s.coop_id = :c ORDER BY s.subscriber_id""", {"c": int(pick)})
if mem.empty:
    st.info("No members have registered under this cooperative yet. They register by "
            "dialling the USSD code and choosing it from the list - which only shows "
            "cooperatives whose ward is confirmed.")
else:
    kk = st.columns(4)
    kk[0].metric("Members", len(mem))
    kk[1].metric("Consented", int(mem.consented.sum()))
    kk[2].metric("Kiswahili", int((mem.preferred_lang == "sw").sum()))
    kk[3].metric("Messages delivered", int(mem.messages_received.sum()))
    st.dataframe(mem, width="stretch", hide_index=True)
    if int(mem.consented.sum()) < len(mem):
        st.warning(f"{len(mem) - int(mem.consented.sum())} member(s) have not consented "
                   f"and will receive nothing until they do.")

st.divider()
st.subheader("My dryer slots")

if me.ward_id:
    plan = q("""SELECT p.plan_date, p.site_name, p.distance_km, p.leave_home_by,
                       p.slot_start, p.slot_end, p.bags_allocated,
                       p.charge_kes_per_moisture_point AS kes_per_point,
                       p.intake_moisture_target_pct AS dry_to_pct,
                       p.contact_phone, p.uses_demo_data, p.demo_fields
                  FROM dryer_plan p WHERE p.ward_id = :w
                 ORDER BY p.plan_date DESC, p.slot_start""", {"w": int(me.ward_id)})
    if plan.empty:
        st.info("No dryer slot allocated to this ward. Slots go to the wards with the "
                "highest A2 heavy-rain risk first, so no slot means no urgency today.")
    else:
        st.dataframe(plan.drop(columns=["demo_fields"]), width="stretch",
                     hide_index=True)
        if plan.uses_demo_data.any():
            fields = sorted({f for s in plan.demo_fields.dropna() for f in s.split(";")})
            st.warning("**The slot times and the capacity behind them are invented.** "
                       "The sites are real and sourced; these fields are not published "
                       "anywhere: " + ", ".join(f"`{f}`" for f in fields)
                       + ". Ring the depot on the number shown before sending a lorry.",
                       icon=":material/warning:")
        est = float(plan.bags_allocated.sum() or 0)
        if est:
            # NCPB charges per moisture point removed, per bag. Three points is a typical
            # 16% to 13% drop, which is the drop A3 asks for.
            rate = float(plan.kes_per_point.dropna().iloc[0]) if plan.kes_per_point.notna().any() else 20.0
            st.metric("Rough drying cost for 3 moisture points",
                      f"KES {est * rate * 3:,.0f}",
                      help=f"{est:,.0f} bags x {rate:.0f} KES per point x 3 points. "
                           f"NCPB's published rate.")

legend()
