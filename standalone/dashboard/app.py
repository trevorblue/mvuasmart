"""Ngao dashboard. Streamlit over the same PostgreSQL views the API reads.

This replaces the APEX pages. It is deliberately plainer than APEX, and in two places it
is deliberately more honest:

  * every probability is shown next to how that alert type was validated, or next to the
    words saying it was not. The old dashboard showed a confidence percentage of 55 to 84
    whether the decision was NONE or ACT, which is worse than showing nothing.
  * demo rows are off by default and, when switched on, are marked in the table and
    counted separately. A screen full of plausible numbers is the easiest way to mislead
    a judge, including by accident.

Run: streamlit run standalone/dashboard/app.py
"""
from __future__ import annotations

import os
import sys
from datetime import date

import pandas as pd
import streamlit as st

try:
    from sqlalchemy import create_engine, text
except ImportError:  # pragma: no cover
    st.error("pip install sqlalchemy psycopg2-binary")
    st.stop()

st.set_page_config(page_title="Ngao", page_icon="⚑", layout="wide")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_env  # noqa: E402

load_env()
DATABASE_URL = os.environ.get("DATABASE_URL", "")
if not DATABASE_URL:
    st.error("DATABASE_URL is not set. Put it in the .env file in the repository root; "
             "see standalone/.env.example.")
    st.stop()


@st.cache_resource
def engine():
    # psycopg2 needs the postgresql+psycopg2 prefix; a bare postgresql:// URL also works,
    # so normalise rather than require the user to know which.
    url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=300)
def q(sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine().connect() as c:
        return pd.read_sql(text(sql), c, params=params or {})


# ===== Sidebar =====
st.sidebar.title("Ngao")
st.sidebar.caption("Ward-level early warnings, Kenya")

counties = q("SELECT DISTINCT county FROM wards ORDER BY county")["county"].tolist()
county = st.sidebar.selectbox("County", ["All"] + counties)
show_demo = st.sidebar.checkbox("Include demo rows", value=False,
                                help="Demo rows fill a screen. They never produce a "
                                     "performance number, and they are marked.")
st.sidebar.divider()

health = q("""SELECT MAX(score_date) AS latest, COUNT(*) AS rows,
                     COUNT(DISTINCT ward_id) AS wards
                FROM risk_scores WHERE is_replay = FALSE""")
latest = health["latest"].iloc[0]
age = (date.today() - latest).days if pd.notna(latest) else None
if age is None:
    st.sidebar.error("no scored rows")
elif age <= 2:
    st.sidebar.success(f"data from {latest} ({age}d old)")
else:
    st.sidebar.warning(f"STALE: {latest} is {age} days old")
st.sidebar.caption(f"{int(health['rows'].iloc[0]):,} scored rows, "
                   f"{int(health['wards'].iloc[0])} wards")

job = q("""SELECT job_name, status, started_at, finished_at FROM job_runs
            ORDER BY started_at DESC LIMIT 1""")
if not job.empty:
    st.sidebar.caption(f"last job: {job['job_name'].iloc[0]} "
                       f"{job['status'].iloc[0]} {job['started_at'].iloc[0]:%d %b %H:%M}")

where = "COALESCE(is_demo, FALSE) = FALSE" if not show_demo else "1=1"
cfilter = " AND lower(county) = lower(:county)" if county != "All" else ""
params = {"county": county} if county != "All" else {}

tabs = st.tabs(["Today", "Ward", "Alerts awaiting approval", "How good is it",
                "Rift Valley fever", "Messages"])

# ===== Today =====
with tabs[0]:
    df = q(f"""SELECT ward_id, ward_name, county, lat, lon, service, alert_type,
                      alert_name, score_date, probability, confidence_pct,
                      confidence_basis, decision, abstain_reason, validation, is_demo
                 FROM v_ward_risk_map
                WHERE {where}{cfilter}
                  AND score_date = (SELECT MAX(score_date) FROM risk_scores
                                     WHERE is_replay = FALSE)
                ORDER BY CASE decision WHEN 'ACT' THEN 0 WHEN 'WATCH' THEN 1 ELSE 2 END,
                         probability DESC NULLS LAST""", params)

    c = st.columns(5)
    c[0].metric("Wards", df["ward_id"].nunique())
    c[1].metric("ACT", int((df.decision == "ACT").sum()))
    c[2].metric("WATCH", int((df.decision == "WATCH").sum()))
    c[3].metric("Abstaining", int((df.decision == "ABSTAIN").sum()))
    c[4].metric("Demo rows", int(df.is_demo.sum()) if "is_demo" in df else 0)

    acting = df[df.decision.isin(["ACT", "WATCH"])]
    if acting.empty:
        st.info("No ward is at ACT or WATCH today. That is a result, not a missing screen.")
    else:
        st.subheader(f"{len(acting)} alerts live")
        st.dataframe(
            acting[["county", "ward_name", "alert_type", "alert_name", "decision",
                    "probability", "confidence_pct", "validation", "is_demo"]],
            use_container_width=True, hide_index=True,
            column_config={
                "probability": st.column_config.ProgressColumn(
                    "probability", min_value=0.0, max_value=1.0, format="%.3f"),
                "confidence_pct": st.column_config.NumberColumn(
                    "confidence", help="Blank means there is no honest second number. "
                                       "The probability already is the uncertainty."),
                "validation": st.column_config.TextColumn("how it was proven", width="large"),
            })

    # The map plots centroids, not filled wards: the boundary polygons lived in Oracle
    # Spatial and are not needed to see where the risk is.
    pts = df[df.decision.isin(["ACT", "WATCH"])].dropna(subset=["lat", "lon"])
    if not pts.empty:
        st.map(pts.rename(columns={"lat": "latitude", "lon": "longitude"}),
               latitude="latitude", longitude="longitude", size=4000)

    with st.expander("Every scored row, including the quiet ones"):
        st.dataframe(df, use_container_width=True, hide_index=True)

# ===== One ward =====
with tabs[1]:
    wards = q(f"""SELECT ward_id, ward_name, county FROM wards
                   WHERE 1=1 {cfilter}
                   ORDER BY county, ward_name""", params)
    if wards.empty:
        st.info("no wards")
    else:
        label = wards.apply(lambda r: f"{r.ward_name} ({r.county})", axis=1)
        pick = st.selectbox("Ward", label)
        wid = int(wards.loc[label == pick, "ward_id"].iloc[0])

        detail = q("""SELECT DISTINCT ON (alert_type)
                             alert_type, alert_name, service, decision, probability,
                             confidence_pct, confidence_basis, abstain_reason,
                             model_version, validation, score_date
                        FROM v_ward_risk_map
                       WHERE ward_id = :w AND COALESCE(is_demo, FALSE) = FALSE
                       ORDER BY alert_type, score_date DESC""", {"w": wid})
        st.dataframe(detail, use_container_width=True, hide_index=True)

        feats = q("""SELECT feature_date, available_date, rain_7d_mm, rain_30d_mm,
                            gfs_rain_d1_mm, gfs_rain_d2_mm, gfs_rain_d3_mm,
                            soil_moist_top, rh_mean_pct, ndvi, vci3m
                       FROM ward_features_daily
                      WHERE ward_id = :w AND available_date <= CURRENT_DATE
                      ORDER BY feature_date DESC LIMIT 30""", {"w": wid})
        if feats.empty:
            st.caption("No feature rows loaded for this ward. The scores above came from "
                       "the CSV the model exporter wrote, not from the feature table.")
        else:
            st.subheader("What the models were looking at")
            st.caption("available_date is the first day the value could have been known. "
                       "A row where it precedes feature_date cannot exist: the database "
                       "refuses it.")
            st.dataframe(feats, use_container_width=True, hide_index=True)

# ===== Approval queue =====
with tabs[2]:
    st.caption("No model sends anything. An officer approves each alert, by name, and "
               "only an approved alert can become an SMS.")
    pend = q("""SELECT a.alert_id, w.county, w.ward_name, a.alert_type, a.severity,
                       a.lang, a.body, a.created_at,
                       (SELECT COUNT(*) FROM v_alert_audience v
                         WHERE v.score_id = a.score_id) AS would_reach
                  FROM alerts a JOIN wards w ON w.ward_id = a.ward_id
                 WHERE a.status = 'PENDING_APPROVAL'
                 ORDER BY a.created_at DESC LIMIT 300""")
    if pend.empty:
        st.info("Nothing awaiting approval.")
    else:
        st.metric("Pending", len(pend))
        st.dataframe(pend, use_container_width=True, hide_index=True)
        st.caption("Approve through the API so the approver's name is recorded: "
                   "POST /alerts/{id}/approve with {\"approved_by\": \"your name\"}")

    sent = q("""SELECT a.alert_type, COUNT(*) AS sent,
                       COUNT(*) FILTER (WHERE m.status = 'DELIVERED') AS delivered
                  FROM alerts a LEFT JOIN messages m ON m.alert_id = a.alert_id
                 WHERE a.status = 'SENT' GROUP BY a.alert_type ORDER BY a.alert_type""")
    if not sent.empty:
        st.subheader("Already sent")
        st.dataframe(sent, use_container_width=True, hide_index=True)

# ===== Performance =====
with tabs[3]:
    st.subheader("What was measured, and what was not")
    st.caption("One row per alert type. The validation text is the one written when the "
               "test was run, not a summary written afterwards.")
    val = q("""SELECT alert_type, model_version, validation,
                      COUNT(*) AS rows,
                      COUNT(confidence_pct) AS rows_with_a_real_confidence
                 FROM risk_scores
                WHERE is_replay = FALSE AND COALESCE(is_demo, FALSE) = FALSE
                GROUP BY alert_type, model_version, validation
                ORDER BY alert_type""")
    st.dataframe(val, use_container_width=True, hide_index=True,
                 column_config={"validation": st.column_config.TextColumn(width="large")})

    card = q("""SELECT alert_type, period, alerts_sent, hits, false_alarms, avg_lead_days
                  FROM v_scorecard ORDER BY period DESC, alert_type""")
    st.subheader("Live scorecard")
    if card.empty:
        st.info("Empty until alerts have been sent and outcomes recorded. It is empty "
                "because nothing has been graded yet, not because the query is broken.")
    else:
        st.dataframe(card, use_container_width=True, hide_index=True)

# ===== B3 =====
with tabs[4]:
    st.subheader("Rift Valley fever: why it cannot say 'vaccinate' on its own")
    st.caption("Stage 1 is satellite weather and vegetation. Stage 2 needs animals that "
               "are already sick, which no satellite can see. Until a vet confirms a "
               "report on the ground, the strongest thing this alert can say is WATCH.")
    try:
        rvf = q("""SELECT ward_id, score_date, weather_probability,
                          confirmed_reports_21d, animals_affected_21d, decision,
                          audience, abstain_reason
                     FROM v_rvf_decision ORDER BY weather_probability DESC LIMIT 100""")
        if rvf.empty:
            st.info("No B3 rows scored.")
        else:
            held = int(rvf.abstain_reason.notna().sum())
            c = st.columns(3)
            c[0].metric("B3 wards scored", len(rvf))
            c[1].metric("Held at WATCH", held,
                        help="Weather favours RVF, but no confirmed livestock report. "
                             "The ACT message is unreachable here by construction.")
            c[2].metric("At ACT", int((rvf.decision == "ACT").sum()))
            st.dataframe(rvf, use_container_width=True, hide_index=True)
    except Exception as exc:
        st.warning(f"v_rvf_decision not present: apply standalone/db/04_rvf_syndromic.sql "
                   f"({exc})")

    cov = q("""SELECT w.county, COUNT(DISTINCT w.ward_id) AS wards,
                      COUNT(DISTINCT s.ward_id) AS wards_reporting
                 FROM wards w LEFT JOIN v_rvf_syndromic s ON s.ward_id = w.ward_id
                GROUP BY w.county ORDER BY w.county""")
    st.subheader("Where the service has eyes on the ground")
    st.dataframe(cov, use_container_width=True, hide_index=True)

# ===== Messages =====
with tabs[5]:
    msg = q("""SELECT m.created_at, m.direction, m.channel, m.phone, m.status, m.cost,
                      m.body
                 FROM messages m ORDER BY m.created_at DESC LIMIT 200""")
    if msg.empty:
        st.info("No messages yet. Register a number over USSD, then send a dry run.")
    else:
        # Phone numbers are personal data and this screen is shown in demos, so the
        # middle digits are hidden. The full number stays in the database.
        msg["phone"] = msg["phone"].str.slice(0, 7) + "***" + msg["phone"].str.slice(-2)
        st.dataframe(msg, use_container_width=True, hide_index=True)

    rep = q("""SELECT report_id, received_at, county, ward_name, report_type,
                      report_count, review_status
                 FROM v_reports_inbox ORDER BY received_at DESC LIMIT 200""")
    st.subheader("Reports from the ground")
    st.caption("Everything arrives as NEEDS_REVIEW. An unreviewed report is a rumour, "
               "and a rumour must not trigger a vaccination message.")
    st.dataframe(rep, use_container_width=True, hide_index=True)
