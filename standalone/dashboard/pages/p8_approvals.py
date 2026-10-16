"""Page 9 in the spec: Alert approvals. The control that keeps a model off a farmer's phone.

The APEX app had an "Alert Approvals" page, and the alerts table carries
status / approved_by / approved_at for it. This is that page.

No model sends anything. An alert is drafted by the daily job as PENDING_APPROVAL, a
named human approves it, and only an APPROVED row can become an SMS. /jobs/send refuses
anything else. That is the single most important design decision in the system, so it
gets its own page rather than a button in a corner.
"""
from __future__ import annotations

import streamlit as st
from sqlalchemy import text

from common import engine, q

st.title("Alerts awaiting approval")
st.caption("Nothing reaches a phone until somebody puts their name to it.")

st.info("The daily job drafts. It does not send. Sending is a separate step, and it "
        "refuses any alert that is not APPROVED.", icon=":material/how_to_reg:")

pend = q("""SELECT a.alert_id, a.alert_type, a.hazard, a.severity, a.lang, a.body,
                   a.created_at, w.ward_name, w.county, r.probability, r.confidence_pct,
                   length(a.body) AS chars,
                   (SELECT COUNT(*) FROM v_alert_audience v WHERE v.score_id = a.score_id)
                     AS would_reach
              FROM alerts a
              JOIN wards w ON w.ward_id = a.ward_id
              LEFT JOIN risk_scores r ON r.score_id = a.score_id
             WHERE a.status = 'PENDING_APPROVAL'
             ORDER BY a.created_at DESC, a.alert_id""")

if pend.empty:
    st.success("Nothing is waiting. Run the daily job to draft today's alerts: "
               "`python standalone/jobs/run_daily.py --skip-export`")
else:
    c = st.columns(4)
    c[0].metric("Pending", len(pend))
    c[1].metric("Wards", int(pend.ward_name.nunique()))
    c[2].metric("People they would reach", int(pend.would_reach.sum()))
    # One SMS per message is the entire unit-economics claim, so a body that creeps past
    # 160 characters doubles the bill and needs to be visible here, not discovered later.
    over = int((pend.chars > 160).sum())
    c[3].metric("Over one SMS", over,
                delta="each costs double" if over else "all fit in one",
                delta_color="inverse" if over else "normal")

    if over:
        st.warning(f"{over} message(s) exceed 160 characters and will be charged as two "
                   f"SMS. Shorten the template in standalone/db/02_alert_types.sql.")

    st.dataframe(
        pend[["alert_id", "county", "ward_name", "alert_type", "severity", "lang",
              "body", "chars", "would_reach", "probability"]],
        width="stretch", hide_index=True,
        column_config={
            "body": st.column_config.TextColumn("the SMS as it will arrive", width="large"),
            "chars": st.column_config.NumberColumn("chars", help="160 = one SMS"),
            "would_reach": st.column_config.NumberColumn("reaches"),
            "probability": st.column_config.ProgressColumn(
                "probability", min_value=0.0, max_value=1.0, format="%.3f"),
        })

    st.divider()
    st.subheader("Approve or reject")

    who = st.text_input("Your name", placeholder="e.g. Trevor Anjeyo",
                        help="Written to approved_by. An approval with no name on it "
                             "is not an approval.")
    pick = st.multiselect(
        "Which alerts", pend.alert_id.tolist(),
        format_func=lambda i: (
            f"#{i} {pend.loc[pend.alert_id == i, 'alert_type'].iloc[0]} "
            f"{pend.loc[pend.alert_id == i, 'ward_name'].iloc[0]} "
            f"({pend.loc[pend.alert_id == i, 'lang'].iloc[0]})"))

    def act(status: str) -> None:
        if not who.strip():
            st.error("Put your name in first.")
            return
        if not pick:
            st.error("Pick at least one alert.")
            return
        with engine().begin() as conn:
            n = conn.execute(text(
                """UPDATE alerts SET status = :s, approved_by = :w, approved_at = now()
                    WHERE alert_id = ANY(:ids) AND status = 'PENDING_APPROVAL'"""),
                {"s": status, "w": who.strip(), "ids": list(map(int, pick))}).rowcount
        q.clear()
        st.success(f"{n} alert(s) marked {status} by {who.strip()}.")
        st.rerun()

    b1, b2 = st.columns(2)
    if b1.button(f"Approve {len(pick)} alert(s)", type="primary",
                 width="stretch", disabled=not pick):
        act("APPROVED")
    if b2.button(f"Reject {len(pick)} alert(s)", width="stretch",
                 disabled=not pick):
        act("REJECTED")

st.divider()
st.subheader("Approved, waiting to be sent")

appr = q("""SELECT a.alert_id, w.county, w.ward_name, a.alert_type, a.lang, a.body,
                   a.approved_by, a.approved_at,
                   (SELECT COUNT(*) FROM v_alert_audience v WHERE v.score_id = a.score_id)
                     AS would_reach
              FROM alerts a JOIN wards w ON w.ward_id = a.ward_id
             WHERE a.status = 'APPROVED' ORDER BY a.approved_at DESC""")
if appr.empty:
    st.caption("None approved.")
else:
    st.dataframe(appr, width="stretch", hide_index=True)
    st.markdown("""
Sending is done from the API, not from this page, because sending real SMS to real phone
numbers should take a deliberate act outside a dashboard somebody might be clicking
through in a demo. **Always dry-run first** - it prints the exact body and the exact
recipients and sends nothing:

```
curl -X POST http://localhost:8000/jobs/send -H "Content-Type: application/json" -d "{\\"dry_run\\": true}"
```

It will also send nothing at all unless `SEND_ENABLED=true` is set in `.env`.
""")

st.divider()
st.subheader("Already sent")
sent = q("""SELECT a.alert_type, COUNT(*) AS alerts,
                   COUNT(m.message_id) AS messages,
                   COUNT(*) FILTER (WHERE m.status = 'DELIVERED') AS delivered,
                   COUNT(*) FILTER (WHERE m.status = 'FAILED') AS failed
              FROM alerts a LEFT JOIN messages m ON m.alert_id = a.alert_id
             WHERE a.status = 'SENT' GROUP BY a.alert_type ORDER BY a.alert_type""")
if sent.empty:
    st.caption("Nothing sent yet.")
else:
    st.dataframe(sent, width="stretch", hide_index=True)
