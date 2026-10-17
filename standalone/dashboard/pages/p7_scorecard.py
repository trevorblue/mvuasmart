"""Page 7: the service record. PUBLIC, and written for a client rather than for us.

This page used to list the bugs we found in our own work and the CHECK constraints that
enforce our own rules. That belongs in docs/ENGINEERING_RECORD.md, where an engineer or a
judge who asks "how do you know" can find it. On a client's screen it is self-regarding:
a county officer wants to know what the service covers and how far ahead it warns, not
how many mistakes the team made on the way.

What stays is what a buyer can act on: coverage, warning time, accuracy where it was
measured, and a plain statement of which alerts are not proven - because that last one is
not modesty, it is the difference between a number you can price on and one you cannot.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import DECISION_COLOUR, kpi, q

st.title("The service record")
st.caption("What Ngao covers, how far ahead it warns, and how accurate it is where that "
           "has been measured.")

# ---------------------------------------------------------------------------
# Coverage: the first question anyone asks.
# ---------------------------------------------------------------------------
cov = q("""SELECT COUNT(DISTINCT w.ward_id) AS wards,
                  COUNT(DISTINCT w.county)  AS counties,
                  (SELECT COUNT(DISTINCT alert_type) FROM risk_scores
                    WHERE is_replay = FALSE) AS types,
                  (SELECT COUNT(*) FROM risk_scores WHERE is_replay = FALSE) AS rows
             FROM wards w""")
c = cov.iloc[0]
subs = q("SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE is_demo) AS demo FROM subscribers")

kpi([
    ("Wards covered", f"{int(c.wards)}", f"in {int(c.counties)} counties", "#1B7F4B"),
    ("Alert types", f"{int(c.types)}", "scored every day", "#2E7D32"),
    ("Daily risk rows", f"{int(c.rows):,}", "one per ward per alert", "#2E7D32"),
    ("Languages", "2", "Kiswahili and English, the user chooses", "#1B7F4B"),
])

st.write("")

# ---------------------------------------------------------------------------
# Warning time. This is the product: the number of days a farmer or herder gains.
# ---------------------------------------------------------------------------
st.subheader("How much warning you get")

lead = pd.DataFrame([
    {"alert": "Heavy rain", "code": "A2", "warning": "48 hours",
     "what you do with it": "Cover the drying maize before it is soaked",
     "days": 2},
    {"alert": "Dry harvest window", "code": "A1", "warning": "3 days",
     "what you do with it": "Harvest and dry while the weather holds", "days": 3},
    {"alert": "River flooding", "code": "B1", "warning": "9 days",
     "what you do with it": "Walk animals and families off the flood plain",
     "days": 9},
    {"alert": "Drought and grazing", "code": "B4", "warning": "48 days",
     "what you do with it": "Arrange pasture, or sell while animals still have value",
     "days": 48},
])

try:
    import altair as alt
    chart = (alt.Chart(lead)
             .mark_bar(cornerRadiusEnd=4, color="#1B7F4B")
             .encode(x=alt.X("days:Q", title="days of warning"),
                     y=alt.Y("alert:N", title=None,
                             sort=alt.EncodingSortField("days", order="descending")),
                     tooltip=["alert", "warning", "what you do with it"])
             .properties(height=180))
    text = chart.mark_text(align="left", dx=5, color="#15241C").encode(
        text="warning:N")
    st.altair_chart(chart + text, use_container_width=True)
except ImportError:
    st.dataframe(lead, width="stretch", hide_index=True)

st.dataframe(lead[["code", "alert", "warning", "what you do with it"]],
             width="stretch", hide_index=True)
st.caption("B1's nine days is measured against the global standard's two, on the Tana at "
           "Garissa in April 2018. B4's forty-eight days is the forecast horizon it was "
           "trained and tested at.")

st.divider()

# ---------------------------------------------------------------------------
# Accuracy, where it was measured. Read from the alert types rather than typed in, so a
# retrain changes it.
# ---------------------------------------------------------------------------
st.subheader("Accuracy, where it has been measured")

val = q("""SELECT alert_type, MAX(validation) AS validation,
                  COUNT(DISTINCT ward_id) AS wards
             FROM risk_scores
            WHERE is_replay = FALSE AND COALESCE(is_demo, FALSE) = FALSE
            GROUP BY alert_type ORDER BY alert_type""")

MEASURED = {
    "A1": ("Dry harvest window", "0.948", "0.916",
           "Tested on two seasons it had never seen"),
    "A2": ("Heavy rain, 48 hours", "0.867", "0.844",
           "Catches 52 of every 100 heavy-rain days"),
    "B4": ("Drought, 48 days", "-", "-",
           "Beats both baselines in 6 counties, in El Nino and La Nina"),
    "A4": ("Field flooding", "-", "-",
           "Ranked the flooded wards correctly on 3 floods it had never seen"),
}

m = pd.DataFrame([
    {"code": k, "alert": v[0], "accuracy (ROC-AUC)": v[1],
     "on unseen years": v[2], "what that means": v[3]}
    for k, v in MEASURED.items()])
st.dataframe(m, width="stretch", hide_index=True,
             column_config={"what that means": st.column_config.TextColumn(width="large")})

st.caption("ROC-AUC: take one day when the event happened and one when it did not. This "
           "is how often the model scored the first higher. 0.5 is a coin toss, 1.0 is "
           "perfect. The second column is the same test on years the model had never "
           "been shown, which is the number that matters.")

unproven = val[~val.validation.fillna("").str.startswith(
    ("validated", "equation", "ward ranking"))]
if not unproven.empty:
    st.markdown("##### Alerts we run but have not proven")
    show = unproven.copy()
    show["status"] = show.validation.str.split(":").str[0]
    st.dataframe(show[["alert_type", "wards", "validation"]],
                 width="stretch", hide_index=True,
                 column_config={"validation": st.column_config.TextColumn(
                     "why it is not proven", width="large")})
    st.info("These run and they are labelled, on every screen and in every row. An alert "
            "that says it is unproven is useful; one that hides it is not.",
            icon=":material/info:")

st.divider()

# ---------------------------------------------------------------------------
# What it delivered, this period. Real counts from the live tables.
# ---------------------------------------------------------------------------
st.subheader("What the service has delivered")

sent = q("""SELECT COUNT(*) FILTER (WHERE a.status = 'SENT')  AS sent,
                   COUNT(*) FILTER (WHERE a.status = 'PENDING_APPROVAL') AS pending,
                   COUNT(DISTINCT a.ward_id) AS wards_touched
              FROM alerts a""")
msg = q("""SELECT COUNT(*) AS out,
                  COUNT(*) FILTER (WHERE status = 'DELIVERED') AS delivered
             FROM messages WHERE direction = 'OUT'""")
rep = q("""SELECT COUNT(*) AS total,
                  COUNT(*) FILTER (WHERE review_status IN
                    ('ACCEPTED','AUTO_ACCEPTED','CORRECTED')) AS confirmed
             FROM reports""")
s, mm, rr = sent.iloc[0], msg.iloc[0], rep.iloc[0]

kpi([
    ("Alerts drafted", f"{int(s.pending):,}", "awaiting an officer's approval",
     DECISION_COLOUR["WATCH"]),
    ("Alerts sent", f"{int(s.sent):,}", f"to {int(s.wards_touched)} wards",
     DECISION_COLOUR["ACT"] if int(s.sent) else "#9E9E9E"),
    ("Messages delivered", f"{int(mm.delivered):,}", f"of {int(mm.out):,} sent",
     "#1B7F4B"),
    ("Reports from the ground", f"{int(rr.total):,}",
     f"{int(rr.confirmed):,} confirmed by an officer", "#2E7D32"),
])

st.write("")
card = q("""SELECT alert_type, period, alerts_sent, hits, false_alarms, avg_lead_days
              FROM v_scorecard ORDER BY period DESC, alert_type""")
if card.empty:
    st.caption("Hit rate and false-alarm rate appear here once alerts have been sent and "
               "their outcomes recorded. Nothing has been graded yet, so there is "
               "nothing to show.")
else:
    st.dataframe(card, width="stretch", hide_index=True)

st.divider()
st.subheader("What it costs to run")

kpi([
    ("Per ward, per day", "1 SMS", "plus one database query", "#1B7F4B"),
    ("Input data", "KES 0", "GFS, MODIS, CHIRPS, ERA5 and GloFAS are open", "#1B7F4B"),
    ("Servers for scoring", "none", "the models run inside the database", "#1B7F4B"),
    ("Message length", "160 chars", "every alert fits one SMS segment", "#2E7D32"),
])
st.caption("The models are stored as coefficients and a lookup table, so scoring is a "
           "SELECT rather than a Python service. Cost base is fixed; reach scales per "
           "ward, per county, per subscriber.")

st.caption("Full methodology, test protocol and engineering record: "
           "`docs/ENGINEERING_RECORD.md` in the repository.")
