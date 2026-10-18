"""Try the phone. A working USSD handset, wired to the real code and the real database.

This is not a mock-up. The keypad calls `standalone.api.ussd.handle()` - the same
function Africa's Talking calls when a real farmer dials the shortcode - against the same
PostgreSQL database every other page reads. So:

  * registering here really creates a subscriber, and they appear on the cooperative page
  * reporting sick animals really writes a NEEDS_REVIEW row, and it appears in the
    review queue, and accepting it there really unlocks B3 stage 2
  * "today's alerts" really reads today's scores for that ward

Which means this page is also the fastest honest test of the whole system. If the USSD
menu shows a farmer nothing, no amount of red on the map matters.

The one thing it does not do is send an SMS, because `SEND_ENABLED` is false in .env. The
message body it would send is shown instead.
"""
from __future__ import annotations

import os
import sys
import uuid

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from common import engine, q  # noqa: E402
from standalone.api import ussd as ussd_flow  # noqa: E402

st.title("Try it on a phone")
st.caption("A real handset. Same code Africa's Talking calls, same database every other "
           "page reads. What you do here actually happens.")

# ---------------------------------------------------------------------------
# Session state is the handset: a phone number, a session id, and the growing string of
# keypresses. Africa's Talking resends the whole keypress history on every step, so the
# simulator has to do the same or it would be testing something easier than reality.
# ---------------------------------------------------------------------------
ss = st.session_state
ss.setdefault("ussd_phone", "+254712000001")
ss.setdefault("ussd_session", uuid.uuid4().hex[:12])
ss.setdefault("ussd_keys", [])
ss.setdefault("ussd_screen", None)
ss.setdefault("ussd_log", [])


def send(text: str) -> str:
    """One round trip, exactly as the gateway does it."""
    with engine().connect() as conn:
        raw = conn.connection
        out = ussd_flow.handle(raw, session_id=ss.ussd_session,
                               phone=ss.ussd_phone, text=text)
        raw.commit()
    ss.ussd_log.append({"sent": text or "(dial)", "got": out})
    q.clear()          # the database just changed; other pages must not read a stale cache
    return out


def press(key: str) -> None:
    ss.ussd_keys.append(key)
    ss.ussd_screen = send("*".join(ss.ussd_keys))


def dial() -> None:
    ss.ussd_session = uuid.uuid4().hex[:12]
    ss.ussd_keys = []
    ss.ussd_log = []
    ss.ussd_screen = send("")


def hang_up() -> None:
    ss.ussd_keys = []
    ss.ussd_screen = None
    ss.ussd_log = []
    ss.ussd_session = uuid.uuid4().hex[:12]


left, right = st.columns([5, 6], gap="large")

# ===================== the handset =====================
with left:
    st.markdown("""
<style>
.ngao-phone{background:#1a1a19;border-radius:26px;padding:16px 14px 20px 14px;
  box-shadow:0 10px 30px rgba(0,0,0,.28);max-width:330px;margin:0 auto}
.ngao-screen{background:#e8eef5;border-radius:6px;min-height:230px;padding:12px 12px;
  font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13.5px;line-height:1.5;
  color:#0b0b0b;white-space:pre-wrap;word-break:break-word}
.ngao-bar{display:flex;justify-content:space-between;color:#898781;font-size:10px;
  padding:0 4px 6px 4px;font-family:ui-monospace,monospace}
.ngao-end{background:#2a78d6;color:#fff;border-radius:4px;padding:2px 6px;font-size:10px}
</style>
""", unsafe_allow_html=True)

    screen = ss.ussd_screen
    if screen is None:
        body = ("Ngao\n\nDial *384*5050#\n\nPress DIAL below.\n\n"
                "This is a feature phone. No internet, no data bundle, no app.")
        tag = ""
    else:
        tag = ("SESSION OPEN" if screen.startswith("CON")
               else "SESSION ENDED" if screen.startswith("END") else "")
        body = screen[4:] if screen[:3] in ("CON", "END") else screen

    st.markdown(
        f"<div class='ngao-phone'>"
        f"<div class='ngao-bar'><span>Safaricom</span>"
        f"<span class='ngao-end'>{tag}</span><span>USSD</span></div>"
        f"<div class='ngao-screen'>{body}</div></div>",
        unsafe_allow_html=True)

    st.write("")
    # The keypad. Only 1-5 and 0 are ever needed by this menu, plus a free-text box for
    # the "how many" screen, which on a real handset is typed the same way.
    rows = [("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("*", "0", "#")]
    live = screen is not None and screen.startswith("CON")
    for r in rows:
        cols = st.columns(3)
        for col, kk in zip(cols, r):
            col.button(kk, key=f"k{kk}", width="stretch", disabled=not live,
                       on_click=press, args=(kk,))

    b1, b2 = st.columns(2)
    b1.button("DIAL *384*5050#", type="primary", width="stretch", on_click=dial)
    b2.button("Hang up", width="stretch", on_click=hang_up,
              disabled=screen is None)

    with st.form("ussd_typed", clear_on_submit=True, border=False):
        typed = st.text_input("Type a number (for 'how many?')",
                              placeholder="e.g. 4", disabled=not live)
        if st.form_submit_button("Send", disabled=not live) and typed.strip():
            press(typed.strip())
            st.rerun()

    st.caption(f"Handset {ss.ussd_phone}  ·  session `{ss.ussd_session}`")
    new = st.text_input("Use a different number", ss.ussd_phone,
                        help="Change this to register a second person and watch the "
                             "cooperative page gain a member.")
    if new != ss.ussd_phone:
        ss.ussd_phone = new
        hang_up()
        st.rerun()

# ===================== what it did =====================
with right:
    st.subheader("What just happened in the database")

    if not ss.ussd_log:
        st.info("""
**Press DIAL.** The first screen is the language choice - the only bilingual screen in
the system, because a farmer who reads Kiswahili should not have to read an English menu
to say so.

Then try these, in order:

| Press | What it does, for real |
|---|---|
| `1` then `2` | register: choose a co-op, a role, consent |
| `1` then `1` | today's real alerts for your ward |
| `1` then `3` | report sick animals - writes a review row |
| `1` then `5` | stop messages |
""")
    else:
        for i, step in enumerate(reversed(ss.ussd_log[-6:]), 1):
            with st.container(border=True):
                st.markdown(f"**sent** `text={step['sent']}`")
                st.code(step["got"], language=None)

    st.divider()

    # Live state for this handset, straight from the tables the menu writes to.
    me = q("""SELECT s.subscriber_id, s.role, s.preferred_lang, s.status, s.is_demo,
                     (s.consent_at IS NOT NULL) AS consented,
                     w.ward_name, w.county, c.coop_name
                FROM subscribers s
                LEFT JOIN wards w ON w.ward_id = s.ward_id
                LEFT JOIN cooperatives c ON c.coop_id = s.coop_id
               WHERE s.phone = :p""", {"p": ss.ussd_phone})

    st.markdown("##### This handset, in the `subscribers` table")
    if me.empty:
        st.warning("Not registered yet. Nothing has been written for this number.")
    else:
        r = me.iloc[0]
        c = st.columns(4)
        c[0].metric("Ward", r.ward_name or "-")
        c[1].metric("Role", r.role or "-")
        c[2].metric("Language", "Kiswahili" if r.preferred_lang == "sw" else "English")
        c[3].metric("Consented", "yes" if r.consented else "NO")
        st.caption(f"Co-op: {r.coop_name or 'none'}  ·  status {r.status}"
                   + ("  ·  DEMO row" if r.is_demo else ""))
        if not r.consented:
            st.error("No consent, so Ngao will send this number nothing - whatever the "
                     "map says. Finish registration to change that.")

    reports = q("""SELECT r.report_id, r.created_at, r.report_type, r.report_count,
                          r.unit, r.review_status, w.ward_name
                     FROM reports r LEFT JOIN wards w ON w.ward_id = r.ward_id
                    WHERE r.payload->>'phone' = :p
                    ORDER BY r.created_at DESC LIMIT 10""", {"p": ss.ussd_phone})
    st.markdown("##### Reports this handset has filed")
    if reports.empty:
        st.caption("None. Dial, then 3, to file one.")
    else:
        st.dataframe(reports, width="stretch", hide_index=True)
        if (reports.review_status == "NEEDS_REVIEW").any():
            st.info("Filed as **NEEDS_REVIEW**. An unreviewed report is a rumour and "
                    "cannot trigger anything. Go to **Reports from the ground**, accept "
                    "it, and a livestock report there unlocks B3's vaccination message "
                    "for that ward.", icon=":material/arrow_forward:")

st.divider()
st.subheader("Going live on Africa's Talking")
a, b = st.columns(2)
with a:
    st.markdown("""
**What is already built**

- `POST /ussd` — this exact menu, as the gateway calls it
- `POST /sms/inbound` — a text message becomes a report
- `POST /sms/delivery` — delivery receipts, which make the reach column real
- `standalone/api/sms.py` — the sender, no SDK, sandbox by default
""")
with b:
    sms_on = os.environ.get("SEND_ENABLED", "").lower() == "true"
    env = os.environ.get("AT_ENVIRONMENT", "sandbox")
    key = "set" if os.environ.get("AT_API_KEY") else "not set"
    st.markdown(f"""
**Current settings, from `.env`**

| | |
|---|---|
| environment | `{env}` |
| API key | {key} |
| sending | **{'ON' if sms_on else 'OFF'}** |

{'Messages WILL leave the machine.' if sms_on else
 'Nothing leaves the machine. The sender returns the body it would have sent.'}
""")
st.caption("Two switches must both be on before a real SMS is sent: AT_ENVIRONMENT=live "
           "and SEND_ENABLED=true. Posting real messages to real farmers by accident is "
           "not recoverable, so it takes two deliberate acts.")
