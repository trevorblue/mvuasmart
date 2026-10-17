"""Page 5: Health watch list. For health officers.

docs/ORACLE_APEX.md, page 5:
  "V_HEALTH_WATCH - Aggregated by ward only"

"Aggregated by ward only" is a privacy rule, not a layout preference, and it is why this
page shows no individual, no phone number and no GPS point. A cholera map that can be
read down to a household is a different and more dangerous object than one read by ward.

The honesty problem on this page is C1, and it is worth stating plainly rather than
burying: C1 is not calibrated and cannot be, because the only available outcome - reported
cases - measures surveillance capacity as much as it measures disease. A county that tests
more finds more. We looked for a way round it and there is not one, so C1 ships as a
conditions index with its probability marked uncalibrated.
"""
from __future__ import annotations

import streamlit as st

from common import freshness_banner, latest_score_date, q, risk_table, ward_map

st.title("Health watch")
st.caption("Cholera conditions and human Rift Valley fever risk, by ward.")
freshness_banner()

st.info("This page is aggregated by ward and shows no individual, no phone number and "
        "no GPS point. That is a rule from the architecture, not a gap.",
        icon=":material/lock:")

d = latest_score_date()
rows = q("""SELECT ward_id, ward_name, county, lat, lon, boundary_geojson,
                   alert_type, alert_name, probability, confidence_pct,
                   confidence_basis, decision, abstain_reason, validation, is_demo
              FROM v_ward_risk_map
             WHERE service = 'HEALTH' AND score_date = :d
               AND COALESCE(is_demo, FALSE) = FALSE""", {"d": d})

if rows.empty:
    st.warning(
        "No HEALTH rows are scored for this date.\n\n"
        "C1 (cholera) is produced at **county** level, not ward level, because county is "
        "the finest geography Kenya publishes cholera case counts at. "
        "`data/models/cholera_risk.py` has an `expand_to_wards()` step that spreads a "
        "county index across its wards, which is a presentation choice and adds no "
        "information. C2 and C3 are routing rules that follow B3 and A3, so they only "
        "appear where those fire.")
else:
    c = st.columns(3)
    c[0].metric("Wards", int(rows.ward_id.nunique()))
    c[1].metric("At ACT", int((rows.decision == "ACT").sum()))
    c[2].metric("At WATCH", int((rows.decision == "WATCH").sum()))
    ward_map(rows, height=460, key="p51")
    st.divider()
    risk_table(rows)

st.divider()
st.subheader("Cholera: what the index is, and what it is not")

st.markdown("""
C1 combines conditions that precede cholera - recent flooding, standing water, rainfall
after a dry spell, population density - into an index per county.

**It is not calibrated to cases, and it will not be.** The only outcome available is
reported cases, and reported cases measure testing and reporting capacity as much as they
measure disease. Calibrating against that number would teach the model where surveillance
is strong, then present the answer as where cholera is. We tried and stopped.

So the probability on a C1 row is **an index, not a frequency**. It ranks counties by how
cholera-favourable conditions are. It does not say "15 in 100".
""")

hist = q("""SELECT alert_type, model_version, validation, COUNT(*) AS rows
              FROM risk_scores
             WHERE alert_type IN ('C1','C2','C3')
             GROUP BY alert_type, model_version, validation ORDER BY alert_type""")
if not hist.empty:
    st.dataframe(hist, width="stretch", hide_index=True,
                 column_config={"validation": st.column_config.TextColumn(
                     "how it was proven", width="large")})

st.divider()
st.subheader("Where the outbreak history came from")
st.markdown("""
The cholera history behind this was extracted from **WHO bulletins**, because no API
publishes Kenyan cholera case counts by county. 52 PDFs were parsed from the WHO IRIS
repository, through its DSpace REST interface, which needs no key.

Parsing them honestly took four attempts. The failures are worth knowing, because each
one produced a plausible wrong number:

- a naive county search attributed **Kisii 26** (a waterborne-disease paragraph),
  **Mandera 8** (respiratory) and **Mombasa 2** (Mpox) to cholera. Fixed by cutting each
  narrative at the next event name.
- counts written as `3 939` were read as `3`. Fixed, then over-corrected so that
  `577` confirmed and `202` deaths merged into `577202`. Fixed again, with a
  case-fatality cross-check that rejects an implausible pair.
- Windows matches filenames case-insensitively, so `*.pdf` and `*.Pdf` counted the same
  52 files twice and produced 104 rows.
""")
