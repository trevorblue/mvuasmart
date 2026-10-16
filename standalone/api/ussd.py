"""The USSD menu. Works on a feature phone, with no data bundle.

How USSD works, because it shapes everything below
--------------------------------------------------
Africa's Talking posts the WHOLE input history on every step, as `text`, with stars
between the choices. First screen: text is "". After the user picks 2: text is "2". After
they then pick 1: text is "2*1". So there is no session state to keep; the position in the
menu is read off the string. `ussd_sessions` is written anyway, because it is the only
record that somebody dialled and what they saw.

The reply starts with CON to keep the session open, or END to close it.

Language first, every time
--------------------------
The first screen is the language choice, and it is the only screen that is bilingual. A
farmer who reads Swahili should not have to read an English menu to say so. Once chosen it
is stored on the subscriber and never asked again.

Consent is a step, not a checkbox
---------------------------------
Registration ends with an explicit yes to receiving messages, and consent_at is only
written on that yes. v_alert_audience requires consent_at IS NOT NULL, so a subscriber who
did not finish registration receives nothing.
"""
from __future__ import annotations

from typing import Any

import psycopg2.extras

T = {
    "sw": {
        "menu": ("CON Ngao\n1. Tahadhari za leo\n2. Jisajili\n3. Ripoti tatizo\n"
                 "4. Badilisha lugha\n5. Acha kupokea"),
        "no_reg": ("CON Nambari yako haijasajiliwa.\n"
                   "1. Jisajili sasa\n0. Toka"),
        "no_alerts": "END Hakuna tahadhari ya {ward} leo. Hali ni ya kawaida.",
        "pick_coop": "CON Chagua chama chako:\n",
        "pick_role": "CON Wewe ni:\n1. Mkulima\n2. Mfugaji\n3. Wote wawili",
        "consent": ("CON Ngao itakutumia tahadhari za hali ya hewa na magonjwa kwa SMS. "
                    "Bure.\n1. Nakubali\n2. Sikubali"),
        "done": "END Umesajiliwa, {ward}. Utapokea tahadhari kwa Kiswahili.",
        "declined": "END Hujasajiliwa. Piga *384*XXXX# wakati wowote.",
        "report": ("CON Ripoti nini?\n1. Mahindi yamelowa\n2. Mifugo wagonjwa\n"
                   "3. Mimba zilizoharibika\n4. Mafuriko"),
        "how_many": "CON Kiasi gani? Andika nambari:",
        "reported": ("END Asante. Ripoti yako imepokelewa na itahakikiwa na mtaalam "
                     "kabla ya kutumika."),
        "lang_set": "END Lugha imebadilishwa kwa Kiswahili.",
        "stopped": "END Umeacha kupokea tahadhari. Piga tena ili kujisajili.",
        "bad": "END Chaguo si sahihi. Piga tena.",
    },
    "en": {
        "menu": ("CON Ngao\n1. Today's alerts\n2. Register\n3. Report a problem\n"
                 "4. Change language\n5. Stop messages"),
        "no_reg": "CON Your number is not registered.\n1. Register now\n0. Exit",
        "no_alerts": "END No alert for {ward} today. Conditions are normal.",
        "pick_coop": "CON Choose your cooperative:\n",
        "pick_role": "CON You are a:\n1. Farmer\n2. Herder\n3. Both",
        "consent": ("CON Ngao will send you weather and disease alerts by SMS. Free.\n"
                    "1. I agree\n2. I do not agree"),
        "done": "END Registered, {ward}. You will receive alerts in English.",
        "declined": "END Not registered. Dial *384*XXXX# any time.",
        "report": ("CON Report what?\n1. Wet maize\n2. Sick animals\n"
                   "3. Animal abortions\n4. Flooding"),
        "how_many": "CON How many? Enter a number:",
        "reported": ("END Thank you. Your report is received and will be checked by an "
                     "officer before it is used."),
        "lang_set": "END Language set to English.",
        "stopped": "END You will not receive alerts. Dial again to re-register.",
        "bad": "END Not a valid choice. Please dial again.",
    },
}

REPORT_TYPES = {"1": ("wet_bags", "bags"), "2": ("livestock_death", "animals"),
                "3": ("abortion", "animals"), "4": ("flooding", None)}


def _rows(conn, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _subscriber(conn, phone: str) -> dict | None:
    r = _rows(conn, """SELECT s.subscriber_id, s.phone, s.ward_id, s.coop_id, s.role,
                              s.preferred_lang, s.consent_at, s.status, w.ward_name
                         FROM subscribers s
                         LEFT JOIN wards w ON w.ward_id = s.ward_id
                        WHERE s.phone = %s""", (phone,))
    return r[0] if r else None


def handle(conn, session_id: str, phone: str, text: str) -> str:
    steps = [s for s in (text or "").split("*") if s != ""]

    with conn.cursor() as cur:
        cur.execute("""INSERT INTO ussd_sessions (session_id, phone, last_text, updated_at)
                       VALUES (%s, %s, %s, now())
                       ON CONFLICT (session_id) DO UPDATE
                         SET last_text = EXCLUDED.last_text, updated_at = now()
                       RETURNING COALESCE(lang_steps, 0)""",
                    (session_id, phone, text or ""))
        lang_steps = cur.fetchone()[0]

    sub = _subscriber(conn, phone)
    lang = (sub or {}).get("preferred_lang") or None

    # A brand new caller has no stored language, so the first screen asks for one. This is
    # the only bilingual screen in the system.
    if lang is None:
        if not steps:
            return "CON Ngao\nChagua lugha / Choose language\n1. Kiswahili\n2. English"
        chosen = {"1": "sw", "2": "en"}.get(steps[0])
        if not chosen:
            return T["sw"]["bad"]
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO subscribers (phone, preferred_lang)
                           VALUES (%s, %s)
                           ON CONFLICT (phone) DO UPDATE
                             SET preferred_lang = EXCLUDED.preferred_lang""",
                        (phone, chosen))
            # Record that, for THIS session, one leading choice belongs to the language
            # screen. The next post in the same session resends it and must skip it.
            cur.execute("""UPDATE ussd_sessions SET lang_steps = 1
                            WHERE session_id = %s""", (session_id,))
        lang, steps = chosen, steps[1:]
        sub = _subscriber(conn, phone)
    elif lang_steps:
        # The language was chosen earlier in this same session. Skip the digit that chose
        # it, so the menu is read from the right position.
        steps = steps[lang_steps:]

    t = T[lang]
    if not steps:
        return t["menu"]

    choice, rest = steps[0], steps[1:]

    # 1. Today's alerts
    if choice == "1":
        if not sub or not sub.get("ward_id"):
            return t["no_reg"]
        alerts = _rows(conn, """
            SELECT DISTINCT ON (alert_type) alert_type, alert_name, decision, probability,
                   confidence_pct
              FROM v_ward_risk_map
             WHERE ward_id = %s AND COALESCE(is_demo, FALSE) = FALSE
               AND decision IN ('ACT','WATCH')
               AND score_date >= CURRENT_DATE - 1
             ORDER BY alert_type, score_date DESC
             LIMIT 4""", (sub["ward_id"],))
        if not alerts:
            return t["no_alerts"].format(ward=sub.get("ward_name") or "")
        lines = [f"END {sub.get('ward_name') or ''}:"]
        for a in alerts:
            pct = f" {int(round(float(a['probability']) * 100))}%" if a["probability"] else ""
            lines.append(f"{a['decision']} {a['alert_name']}{pct}")
        # USSD screens truncate around 182 characters, so cut here rather than let the
        # network cut mid-word.
        return "\n".join(lines)[:180]

    # 2. Register
    if choice == "2":
        coops = _rows(conn, """SELECT coop_id, COALESCE(short_name, coop_name) AS nm,
                                      ward_id
                                 FROM cooperatives
                                WHERE is_demo = FALSE AND ward_id IS NOT NULL
                                ORDER BY nm LIMIT 8""")
        if not rest:
            if not coops:
                return ("END No cooperatives are registered yet. Ask your county office "
                        "to add yours." if lang == "en" else
                        "END Hakuna chama kilichosajiliwa. Omba ofisi ya kaunti kiongeze.")
            menu = t["pick_coop"] + "\n".join(
                f"{i + 1}. {c['nm']}" for i, c in enumerate(coops))
            return menu
        if len(rest) == 1:
            return t["pick_role"]
        if len(rest) == 2:
            return t["consent"]

        # rest = [coop choice, role choice, consent]
        try:
            coop = coops[int(rest[0]) - 1]
        except (ValueError, IndexError):
            return t["bad"]
        role = {"1": "farmer", "2": "herder", "3": "both"}.get(rest[1])
        if not role:
            return t["bad"]
        if rest[2] != "1":
            return t["declined"]

        with conn.cursor() as cur:
            cur.execute("""UPDATE subscribers
                              SET ward_id = %s, coop_id = %s, role = %s,
                                  consent_at = now(), status = 'ACTIVE'
                            WHERE phone = %s""",
                        (coop["ward_id"], coop["coop_id"], role, phone))
        ward = _rows(conn, "SELECT ward_name FROM wards WHERE ward_id = %s",
                     (coop["ward_id"],))
        return t["done"].format(ward=ward[0]["ward_name"] if ward else "")

    # 3. Report a problem
    if choice == "3":
        if not sub or not sub.get("ward_id"):
            return t["no_reg"]
        if not rest:
            return t["report"]
        rtype = REPORT_TYPES.get(rest[0])
        if not rtype:
            return t["bad"]
        name, unit = rtype
        if unit and len(rest) == 1:
            return t["how_many"]
        count = None
        if unit:
            try:
                count = int(rest[1])
            except (ValueError, IndexError):
                return t["bad"]
        with conn.cursor() as cur:
            # NEEDS_REVIEW, always. An unreviewed report is a rumour, and a rumour must
            # never trigger a vaccination message. This is the same gate as
            # v_rvf_syndromic, enforced at the point of entry.
            cur.execute("""INSERT INTO reports (ward_id, report_type, report_count, unit,
                                                source, review_status, payload)
                           VALUES (%s,%s,%s,%s,'USSD','NEEDS_REVIEW',%s)""",
                        (sub["ward_id"], name, count, unit,
                         psycopg2.extras.Json({"phone": phone, "ussd_text": text})))
        return t["reported"]

    # 4. Change language
    if choice == "4":
        if not rest:
            return "CON 1. Kiswahili\n2. English"
        chosen = {"1": "sw", "2": "en"}.get(rest[0])
        if not chosen:
            return t["bad"]
        with conn.cursor() as cur:
            cur.execute("UPDATE subscribers SET preferred_lang = %s WHERE phone = %s",
                        (chosen, phone))
        return T[chosen]["lang_set"]

    # 5. Stop
    if choice == "5":
        with conn.cursor() as cur:
            cur.execute("UPDATE subscribers SET status = 'STOPPED' WHERE phone = %s",
                        (phone,))
        return t["stopped"]

    return t["bad"]
