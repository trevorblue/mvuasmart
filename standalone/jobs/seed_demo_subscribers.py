"""Create clearly-labelled demo subscribers, so the phone-side pages have something real to show.

Why this is acceptable, and where the line is
---------------------------------------------
No real farmer has registered yet, so "What a farmer sees" and the cooperative view had
nothing to display. Filling them with demo subscribers follows the rule this project has
used throughout: use the real data where it exists, fill the rest with demo data, and
label which is which.

Three safeguards make these safe rather than misleading:

  1. `is_demo = TRUE` on every row, and the pages print it.
  2. The phone numbers are in the +25470000000x reserved-looking block and are
     deliberately NOT real Kenyan subscriber numbers. If a send ever ran against them it
     would fail at the gateway rather than text a stranger.
  3. They cannot contaminate a measurement. `risk_scores` carries the model output and no
     subscriber touches it; the honesty constraint `ck_rs_demo_no_confidence` is about
     that table. A demo subscriber can only ever affect who a message would go to, which
     is exactly what these pages exist to show.

They are attached to real wards and real cooperatives, because the point is to exercise
the audience rules - role matching, consent, the cooldown, the weekly cap - and those
rules only mean something against a real ward with real scores in it.

Usage:
  python standalone/jobs/seed_demo_subscribers.py
  python standalone/jobs/seed_demo_subscribers.py --remove
"""
from __future__ import annotations

import argparse
import os
import sys

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402

PREFIX = "+2547000000"      # the demo block; every seeded number starts with this

# role, language, and whether they finished registration. The mix is deliberate: one
# farmer who never consented and one herder with no cooperative, because those two cases
# are the ones that silently receive nothing, and a demo that only shows the happy path
# hides the most common real-world failure.
PEOPLE = [
    {"n": 1, "role": "farmer",  "lang": "sw", "consent": True,
     "note": "maize farmer, Kiswahili, fully registered"},
    {"n": 2, "role": "farmer",  "lang": "en", "consent": True,
     "note": "maize farmer, English, fully registered"},
    {"n": 3, "role": "both",    "lang": "sw", "consent": True,
     "note": "farms and keeps animals"},
    {"n": 4, "role": "farmer",  "lang": "sw", "consent": False,
     "note": "started registering and never consented - receives NOTHING"},
    {"n": 5, "role": "herder",  "lang": "sw", "consent": True,
     "note": "herder in a herder county"},
    {"n": 6, "role": "herder",  "lang": "en", "consent": True,
     "note": "herder, English"},
    {"n": 7, "role": "health_promoter", "lang": "sw", "consent": True,
     "note": "community health promoter - gets the C-series only"},
    {"n": 8, "role": "committee", "lang": "sw", "consent": True,
     "note": "ward drought committee - gets B4"},
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--remove", action="store_true",
                    help="delete every demo subscriber in the demo phone block")
    a = ap.parse_args()

    url = database_url()
    print(f"connecting to {redact(url)}")
    conn = psycopg2.connect(url)
    try:
        if a.remove:
            with conn, conn.cursor() as cur:
                # Messages reference subscribers, so they go first.
                cur.execute("DELETE FROM messages WHERE phone LIKE %s", (PREFIX + "%",))
                cur.execute("DELETE FROM subscribers WHERE phone LIKE %s AND is_demo",
                            (PREFIX + "%",))
                print(f"removed {cur.rowcount} demo subscriber(s)")
            return

        with conn, conn.cursor() as cur:
            # Farmer-side people go in the county that actually has A1 and A2 scored;
            # herder-side people go where B4 and B3 are. Putting a herder in Uasin Gishu
            # would demonstrate nothing, because no herder alert is scored there.
            cur.execute("""SELECT c.coop_id, c.ward_id, w.county
                             FROM cooperatives c JOIN wards w ON w.ward_id = c.ward_id
                            WHERE c.ward_id IS NOT NULL
                            ORDER BY w.county, c.coop_id""")
            coops = cur.fetchall()
            if not coops:
                sys.exit("No cooperative has a confirmed ward, so a demo subscriber "
                         "would have nowhere to live. Run load_data.py first.")

            farm = [c for c in coops if c[2] == "Uasin Gishu"] or coops
            herd = [c for c in coops if c[2] != "Uasin Gishu"] or coops

            rows = []
            for i, person in enumerate(PEOPLE):
                pool = farm if person["role"] in ("farmer", "both") else herd
                coop_id, ward_id, county = pool[i % len(pool)]
                rows.append((
                    f"{PREFIX}{person['n']}", ward_id, coop_id, person["role"],
                    person["lang"], person["consent"], True,
                ))

            psycopg2.extras.execute_values(
                cur,
                """INSERT INTO subscribers
                     (phone, ward_id, coop_id, role, preferred_lang, consent_at, is_demo)
                   VALUES %s
                   ON CONFLICT (phone) DO UPDATE SET
                     ward_id = EXCLUDED.ward_id, coop_id = EXCLUDED.coop_id,
                     role = EXCLUDED.role, preferred_lang = EXCLUDED.preferred_lang,
                     consent_at = EXCLUDED.consent_at, is_demo = TRUE""",
                rows,
                template="(%s, %s, %s, %s, %s, CASE WHEN %s THEN now() END, %s)")

            cur.execute("""SELECT s.phone, s.role, s.preferred_lang,
                                  (s.consent_at IS NOT NULL), w.ward_name, w.county
                             FROM subscribers s JOIN wards w ON w.ward_id = s.ward_id
                            WHERE s.phone LIKE %s ORDER BY s.phone""", (PREFIX + "%",))
            print(f"\n{'phone':<16}{'role':<18}{'lang':<6}{'consent':<9}ward")
            for ph, role, lang, cons, ward, county in cur.fetchall():
                print(f"{ph:<16}{role:<18}{lang:<6}{'yes' if cons else 'NO':<9}"
                      f"{ward}, {county}")

            cur.execute("""SELECT COUNT(*) FROM v_alert_audience
                            WHERE phone LIKE %s""", (PREFIX + "%",))
            print(f"\nthese subscribers currently qualify for "
                  f"{cur.fetchone()[0]} alert(s)")
            print("\nEvery row is is_demo = TRUE and the numbers are not real "
                  "subscribers.\nSending stays off until SEND_ENABLED=true in .env.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
