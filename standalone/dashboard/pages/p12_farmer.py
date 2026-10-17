"""What one farmer or herder actually receives. The view from the phone.

Every other page on this dashboard is for somebody looking down at many wards. This one
looks up from a single handset, because that is the only place the system does anything
at all: an officer reading a map changes nothing until a message reaches a person.

It is also the fastest way to catch a certain kind of nonsense. A ward can be at ACT on
the map while the farmer in it receives nothing, because they never consented, or their
role does not match the audience, or the weekly cap is already full. That gap is invisible
on a map and obvious here.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import DECISION_COLOUR, DECISION_MEANING, q

st.title("What a farmer sees")
st.caption("The same data, from the handset rather than from above.")

subs = q("""SELECT s.subscriber_id, s.phone, s.role, s.preferred_lang, s.status,
                   s.consent_at, w.ward_id, w.ward_name, w.county, c.coop_name
              FROM subscribers s
              LEFT JOIN wards w ON w.ward_id = s.ward_id
              LEFT JOIN cooperatives c ON c.coop_id = s.coop_id
             ORDER BY s.subscriber_id""")

if subs.empty:
    st.info("""
Nobody is registered yet, so this page has no handset to show.

Somebody registers by dialling the USSD code and choosing a language, a cooperative, a
role and then consenting. You can do it against the live API without a phone:

```
curl -X POST http://localhost:8000/ussd -d "sessionId=demo&phoneNumber=%2B254700000001&text="
```

and then walk the menu with `text=2`, `text=2*2`, and so on.
""")
    st.stop()

# Pick a handset. The phone number is masked in the label, because this screen gets shown
# in demos and a ward with three subscribers makes a number personally identifying.
def mask(p: str) -> str:
    return (p[:7] + "***" + p[-2:]) if p and len(p) > 9 else "***"


label = {int(r.subscriber_id): (f"{mask(r.phone)} - {r.ward_name or 'no ward'} "
                                f"({r.role or 'no role'}, {r.preferred_lang})")
         for r in subs.itertuples()}
pick = st.selectbox("Handset", subs.subscriber_id.tolist(),
                    format_func=lambda i: label[int(i)])
me = subs[subs.subscriber_id == pick].iloc[0]

c = st.columns(5)
c[0].metric("Ward", me.ward_name or "not set")
c[1].metric("County", me.county or "-")
c[2].metric("Role", me.role or "not set")
c[3].metric("Language", "Kiswahili" if me.preferred_lang == "sw" else "English")
c[4].metric("Consented", "yes" if pd.notna(me.consent_at) else "NO")

if pd.isna(me.consent_at):
    st.error("**This person has not consented, so Ngao will send them nothing** - "
             "whatever the map says about their ward. `v_alert_audience` requires "
             "`consent_at IS NOT NULL`. An unfinished registration is silent by design.",
             icon=":material/block:")
if not me.ward_id:
    st.error("**No ward, so no alert can be addressed to them.** This happens when their "
             "cooperative's ward has not been confirmed by the county - 6 of the 14 "
             "cooperatives are in that state.", icon=":material/location_off:")

st.divider()
st.subheader("Messages this handset has actually received")

msgs = q("""SELECT m.created_at, m.channel, m.direction, m.status, m.body, m.cost,
                   a.alert_type
              FROM messages m
              LEFT JOIN alerts a ON a.alert_id = m.alert_id
             WHERE m.phone = :p ORDER BY m.created_at DESC LIMIT 50""",
         {"p": me.phone})

if msgs.empty:
    st.info("No messages sent or received on this number yet. Alerts are drafted and "
            "wait for approval; sending is a separate, deliberate step.")
else:
    for _, m in msgs.iterrows():
        side = "received" if m.direction == "OUT" else "sent by them"
        with st.container(border=True):
            st.markdown(f"**{m.alert_type or m.channel}** · {side} · `{m.status}`")
            st.markdown(f"> {m.body}")
            st.caption(f"{m.created_at:%d %b %Y %H:%M}"
                       + (f"  ·  cost {m.cost}" if m.cost else ""))

st.divider()
st.subheader("What is waiting to go to this handset")

pend = q("""SELECT a.alert_id, a.alert_type, a.severity, a.body, a.status,
                   length(a.body) AS chars, r.probability, r.confidence_pct,
                   t.name AS alert_name
              FROM alerts a
              JOIN alert_types t ON t.alert_type = a.alert_type
              LEFT JOIN risk_scores r ON r.score_id = a.score_id
             WHERE a.ward_id = :w AND a.lang = :l
               AND a.status IN ('PENDING_APPROVAL','APPROVED')
             ORDER BY a.created_at DESC""",
         {"w": int(me.ward_id) if me.ward_id else -1, "l": me.preferred_lang})

if pend.empty:
    st.success("Nothing queued for this ward in this language. Most days that is the "
               "right answer.")
else:
    for _, a in pend.iterrows():
        colour = DECISION_COLOUR["ACT" if a.severity == "warning" else "WATCH"]
        with st.container(border=True):
            st.markdown(
                f"<span style='background:{colour};color:#fff;padding:2px 8px;"
                f"border-radius:3px;font-size:12px'>{a.alert_type} "
                f"{a.severity}</span> &nbsp; <b>{a.alert_name}</b>",
                unsafe_allow_html=True)
            st.markdown(f"> {a.body}")
            bits = [f"{a.chars} characters, so {1 if a.chars <= 160 else 2} SMS"]
            if pd.notna(a.probability):
                bits.append(f"probability {float(a.probability) * 100:.0f}%")
            bits.append("awaiting an officer's approval" if a.status == "PENDING_APPROVAL"
                        else "approved, not yet sent")
            st.caption("  ·  ".join(bits))

st.divider()
st.subheader("Why they might get nothing even when the ward is red")

if me.ward_id:
    reach = q("""SELECT COUNT(*) AS n FROM v_alert_audience WHERE subscriber_id = :s""",
              {"s": int(pick)})
    live = q("""SELECT alert_type, decision, probability FROM v_ward_risk_map
                 WHERE ward_id = :w AND decision IN ('ACT','WATCH')
                   AND COALESCE(is_demo, FALSE) = FALSE""",
             {"w": int(me.ward_id)})
    k = st.columns(2)
    k[0].metric("Live alerts in their ward", len(live))
    k[1].metric("Alerts they qualify for", int(reach.n.iloc[0]))

    if len(live) and int(reach.n.iloc[0]) == 0:
        st.warning(f"""
**Their ward has {len(live)} live alert(s) and they qualify for none.** One of four
things is true, and all four are deliberate:

1. **No consent** — `consent_at` is null.
2. **Role mismatch** — the alert's audience is `herder` and they registered as `farmer`,
   or the reverse. A farmer does not need a vaccination message.
3. **Cooldown** — they already had this hazard inside its cooldown window: 24 hours for
   floods, 72 for disease, a week for drought. Repeating it does not add information.
4. **Weekly cap** — three messages in seven days already. Floods and disease override the
   cap; drought and aflatoxin do not, because an alert nobody reads is worse than no
   alert.
""", icon=":material/filter_alt:")
    elif len(live):
        st.success(f"They qualify for {int(reach.n.iloc[0])} of the "
                   f"{len(live)} live alert(s) in their ward.")

with st.expander("What the four decision words mean on a phone"):
    for k2, (short, long) in DECISION_MEANING.items():
        st.markdown(f"**{k2} — {short}.** {long}")
    st.caption("A farmer never sees the word ABSTAIN or NONE: those produce no message "
               "at all. They exist on the dashboard so an officer can see the system "
               "chose silence, and why.")
