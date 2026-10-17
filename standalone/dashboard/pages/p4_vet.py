"""Page 4: Vet priority list. For vets.

docs/ORACLE_APEX.md, page 4:
  "V_VET_PRIORITY - Ranked IR, RVF Watch shows **before** herder Act"

That ordering rule is deliberate and it is kept. A vet is the person who can confirm an
outbreak, so a ward where the weather favours Rift Valley fever but nobody has confirmed
anything is the most useful place to send them - more useful than a ward already at ACT,
where the answer is known and the vaccine is the response.

This page is also where B3's limit is visible rather than described: a ward can sit at
WATCH with a high weather probability indefinitely, and the ACT message stays out of
reach until a vet accepts a report on page 3.
"""
from __future__ import annotations

import streamlit as st

from common import freshness_banner, q, ward_map

st.title("Vet priority list")
st.caption("Where to go first for Rift Valley fever, and why.")
freshness_banner()

st.warning(
    "**B3 is not validated.** We tested it against the 2018 Garissa outbreak, which it "
    "had never seen, and wrote the test down first. It failed: one day of warning "
    "instead of weeks. We published that. It was then rebuilt in two stages, and stage 2 "
    "cannot fire on satellite data alone - which is why this page ranks unconfirmed "
    "wards above confirmed ones.", icon=":material/warning:")

try:
    rvf = q("""SELECT d.ward_id, w.ward_name, w.county, w.centroid_lat AS lat,
                      w.centroid_lon AS lon, w.boundary AS boundary_geojson,
                      d.score_date, d.weather_probability AS probability,
                      d.confirmed_reports_21d, d.animals_affected_21d,
                      d.decision, d.audience, d.abstain_reason,
                      'B3' AS alert_type, 'Rift Valley fever' AS alert_name,
                      NULL::numeric AS confidence_pct,
                      'stage 1 weather only until a report is confirmed' AS confidence_basis
                 FROM v_rvf_decision d
                 JOIN wards w ON w.ward_id = d.ward_id
                ORDER BY
                  -- the ordering rule from the spec: unconfirmed WATCH outranks ACT,
                  -- because that is where a vet's visit changes the answer
                  CASE WHEN d.confirmed_reports_21d = 0 AND d.weather_probability >= 0.35
                       THEN 0 ELSE 1 END,
                  d.weather_probability DESC""")
except Exception as exc:
    st.error(f"v_rvf_decision is missing. Apply standalone/db/04_rvf_syndromic.sql. ({exc})")
    st.stop()

if rvf.empty:
    st.info("No B3 rows have been scored. The herder counties need a scoring run: "
            "python standalone/jobs/run_daily.py")
    st.stop()

c = st.columns(4)
c[0].metric("Wards scored", len(rvf))
unconfirmed = rvf[(rvf.confirmed_reports_21d == 0) & (rvf.probability >= 0.35)]
c[1].metric("Worth a visit", len(unconfirmed),
            help="Weather favours RVF and nobody has confirmed anything. A vet's visit "
                 "resolves it either way.")
c[2].metric("Confirmed on the ground", int((rvf.confirmed_reports_21d > 0).sum()))
c[3].metric("At ACT", int((rvf.decision == "ACT").sum()),
            help="Requires both the weather signal and a vet-confirmed report.")

ward_map(rvf, height=460, key="p41")

st.divider()
st.subheader("Go here first")
if unconfirmed.empty:
    st.success("No ward has an unresolved weather signal.")
else:
    st.dataframe(
        unconfirmed[["county", "ward_name", "probability", "confirmed_reports_21d",
                     "decision", "abstain_reason"]],
        width="stretch", hide_index=True,
        column_config={
            "probability": st.column_config.ProgressColumn(
                "weather probability", min_value=0.0, max_value=1.0, format="%.3f"),
            "confirmed_reports_21d": st.column_config.NumberColumn("confirmed reports"),
            "abstain_reason": st.column_config.TextColumn("why it is held", width="large"),
        })

st.divider()
st.subheader("Every B3 ward")
st.dataframe(
    rvf[["county", "ward_name", "probability", "confirmed_reports_21d",
         "animals_affected_21d", "decision", "audience"]],
    width="stretch", hide_index=True,
    column_config={"probability": st.column_config.ProgressColumn(
        "weather probability", min_value=0.0, max_value=1.0, format="%.3f")})

with st.expander("The syndromic feed that unlocks stage 2"):
    st.caption("Vet-confirmed livestock reports per ward per day: abortions, young-stock "
               "deaths, haemorrhagic signs. This is the field stage 2 was waiting for, "
               "and Ngao already collects it through the USSD menu.")
    syn = q("""SELECT s.ward_id, w.ward_name, w.county, s.report_date, s.reports,
                      s.animals_affected, s.syndromes
                 FROM v_rvf_syndromic s JOIN wards w ON w.ward_id = s.ward_id
                ORDER BY s.report_date DESC LIMIT 100""")
    if syn.empty:
        st.info("Nothing confirmed yet, so stage 2 cannot fire anywhere. Accept a "
                "livestock report on the Reports page and it appears here.")
    else:
        st.dataframe(syn, width="stretch", hide_index=True)
