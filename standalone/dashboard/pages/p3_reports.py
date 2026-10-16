"""Page 3: Reports inbox and review queue. For all officers.

docs/ORACLE_APEX.md, page 3:
  "V_REPORTS_INBOX, V_REVIEW_QUEUE - Map + Interactive Report; review tab with
   Accept / Correct / Reject (form updates REPORTS)"

The Accept / Correct / Reject buttons are the point of this page, and they are the single
most consequential control in the whole system: accepting a livestock report is what
unlocks B3's "vaccinate now" message. So the button writes who reviewed it, and a
rejected report can never reach v_rvf_syndromic.
"""
from __future__ import annotations

import streamlit as st
from sqlalchemy import text

from common import engine, q

st.title("Reports from the ground")
st.caption("What farmers and herders have sent in by USSD or SMS, and what a human has "
           "decided about each one.")

st.info("Every report arrives as NEEDS_REVIEW. An unreviewed report is a rumour, and a "
        "rumour must not trigger a vaccination message. That is why this page exists.",
        icon=":material/info:")

tab_queue, tab_all, tab_coverage = st.tabs(
    ["Review queue", "All reports", "Where we have eyes"])

with tab_queue:
    pend = q("""SELECT r.report_id, r.created_at, w.county, w.ward_name,
                       r.report_type, r.report_count, r.unit, r.source,
                       r.ai_confidence, r.payload::text AS payload
                  FROM reports r LEFT JOIN wards w ON w.ward_id = r.ward_id
                 WHERE r.review_status = 'NEEDS_REVIEW'
                 ORDER BY r.created_at DESC LIMIT 200""")

    if pend.empty:
        st.success("Nothing waiting. Every report has been looked at.")
    else:
        st.metric("Waiting for review", len(pend))
        st.dataframe(pend, width="stretch", hide_index=True)

        st.markdown("#### Decide on one")
        who = st.text_input("Your name", placeholder="e.g. Trevor Anjeyo",
                            help="Recorded against the decision. A decision with no "
                                 "name on it is not a review.")
        rid = st.selectbox("Report", pend["report_id"].tolist(),
                           format_func=lambda i: (
                               f"#{i} - "
                               f"{pend.loc[pend.report_id == i, 'report_type'].iloc[0]} "
                               f"in {pend.loc[pend.report_id == i, 'ward_name'].iloc[0]}"))

        b1, b2, b3 = st.columns(3)

        def decide(status: str, corrected: int | None = None) -> None:
            if not who.strip():
                st.error("Put your name in first.")
                return
            with engine().begin() as conn:
                # reviewed_by is a FK to app_users, so the reviewer is created on first
                # use rather than silently dropped.
                uid = conn.execute(text(
                    """INSERT INTO app_users (username, app_role)
                       VALUES (:u, 'AGRI_OFFICER')
                       ON CONFLICT (username) DO UPDATE SET username = EXCLUDED.username
                       RETURNING user_id"""), {"u": who.strip()}).scalar()
                conn.execute(text(
                    """UPDATE reports
                          SET review_status = :s, reviewed_by = :uid,
                              report_count = COALESCE(:c, report_count)
                        WHERE report_id = :rid"""),
                    {"s": status, "uid": uid, "c": corrected, "rid": int(rid)})
            q.clear()
            st.success(f"Report #{rid} marked {status} by {who.strip()}.")
            st.rerun()

        if b1.button("Accept", type="primary", width="stretch"):
            decide("ACCEPTED")
        new_count = b2.number_input("corrected count", min_value=0, step=1, value=0,
                                    label_visibility="collapsed")
        if b2.button("Correct the count", width="stretch"):
            decide("CORRECTED", int(new_count))
        if b3.button("Reject", width="stretch"):
            decide("REJECTED")

        st.caption("Accept feeds B3 stage 2 within 21 days. Reject means it has been "
                   "looked at and dismissed, and it can never feed anything.")

with tab_all:
    allr = q("""SELECT r.report_id, r.created_at, w.county, w.ward_name, r.report_type,
                       r.report_count, r.unit, r.source, r.review_status,
                       u.username AS reviewed_by
                  FROM reports r
                  LEFT JOIN wards w ON w.ward_id = r.ward_id
                  LEFT JOIN app_users u ON u.user_id = r.reviewed_by
                 ORDER BY r.created_at DESC LIMIT 500""")
    if allr.empty:
        st.info("No reports yet. They arrive when somebody dials the USSD code and "
                "picks 'Report a problem', or texts the shortcode.")
    else:
        counts = allr.review_status.value_counts()
        cols = st.columns(len(counts))
        for col, (k, v) in zip(cols, counts.items()):
            col.metric(k.replace("_", " ").title(), int(v))
        st.dataframe(allr, width="stretch", hide_index=True)

with tab_coverage:
    st.caption("An alert that depends on reports can only fire where somebody is "
               "reporting. This says where the service has eyes on the ground and "
               "where it is blind.")
    cov = q("""SELECT w.county,
                      COUNT(DISTINCT w.ward_id) AS wards,
                      COUNT(DISTINCT r.ward_id) AS wards_reporting,
                      ROUND(100.0 * COUNT(DISTINCT r.ward_id)
                            / NULLIF(COUNT(DISTINCT w.ward_id), 0), 1) AS pct
                 FROM wards w
                 LEFT JOIN reports r ON r.ward_id = w.ward_id
                      AND r.review_status IN ('ACCEPTED','AUTO_ACCEPTED','CORRECTED')
                GROUP BY w.county ORDER BY w.county""")
    st.dataframe(cov, width="stretch", hide_index=True,
                 column_config={"pct": st.column_config.ProgressColumn(
                     "% of wards reporting", min_value=0, max_value=100, format="%.1f%%")})
    st.caption("Subscribers per county determines this. A county with no subscribers "
               "will read 0% for ever, however good the satellite signal is.")
