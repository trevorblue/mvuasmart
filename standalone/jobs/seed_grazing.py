"""Seed grazing options with weekly herd caps, labelled as demo where they are invented.

Why a cap is the whole point
----------------------------
B4 tells a herder that drought is coming in seven weeks. The obvious response - move the
animals to whatever pasture is left - destroys that pasture if everyone does it at once.
So an option carries a weekly carrying capacity in TLU, and the allocation refuses to
exceed it. Without the cap, the alert makes the problem worse. That is the failure this
table exists to prevent.

What is real here and what is not
---------------------------------
REAL   the ward, its boundary, its area in km2, and its measured VCI3M (B4_OBS). Which
       wards have grazing left is a satellite measurement, not a guess.
REAL   the TLU conversion factors: cattle 0.7, sheep or goat 0.1, camel 1.0. Standard.
DEMO   the carrying capacity in TLU per week, and the area names.

The capacity is estimated from ward area and measured vegetation condition using a
stocking rate for semi-arid Kenyan rangeland. That makes it a defensible order of
magnitude rather than a number pulled from the air, but it is NOT a rangeland survey and
every row says so. A county livestock officer's real figures replace it with an UPDATE.

Usage:
  python standalone/jobs/seed_grazing.py
  python standalone/jobs/seed_grazing.py --remove
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402

# Hectares of semi-arid rangeland needed per TLU per year, a commonly cited range for
# Kenyan ASAL. The conservative end is used, because over-estimating capacity is the
# mistake that kills pasture.
HA_PER_TLU_YEAR = 12.0
# Only a fraction of a ward is usable grazing: the rest is settlement, cropland, bare
# rock or too far from water.
USABLE_FRACTION = 0.35
DEMO_NOTE = ("capacity ESTIMATED from ward area x measured VCI3M at a conservative "
             "semi-arid stocking rate; not a rangeland survey")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--min-vci", type=float, default=35.0,
                    help="only offer wards at or above this VCI3M; NDMA's threshold")
    a = ap.parse_args()

    url = database_url()
    print(f"connecting to {redact(url)}")
    conn = psycopg2.connect(url)
    try:
        if a.remove:
            with conn, conn.cursor() as cur:
                cur.execute("DELETE FROM grazing_options WHERE area_name LIKE '%(est.)'")
                print(f"removed {cur.rowcount} estimated grazing option(s)")
            return

        week = date.today() - timedelta(days=date.today().weekday())

        with conn, conn.cursor() as cur:
            # A ward can only be offered as grazing if its vegetation is actually above
            # the drought threshold. Offering a ward that is itself in drought would be
            # worse than offering nothing.
            cur.execute("""
                SELECT r.ward_id, w.ward_name, w.county, w.area_km2, r.raw_score AS vci
                  FROM risk_scores r
                  JOIN wards w ON w.ward_id = r.ward_id
                 WHERE r.alert_type = 'B4_OBS'
                   AND r.score_date = (SELECT MAX(score_date) FROM risk_scores
                                        WHERE alert_type = 'B4_OBS')
                   AND r.raw_score >= %s
                   AND w.area_km2 IS NOT NULL
                 ORDER BY r.raw_score DESC""", (a.min_vci,))
            rows = cur.fetchall()
            if not rows:
                sys.exit(f"No ward has a measured VCI3M of {a.min_vci} or more, so there "
                         f"is no grazing to offer. That is a result, not an error.")

            payload = []
            for ward_id, ward_name, county, area_km2, vci in rows:
                usable_ha = float(area_km2) * 100.0 * USABLE_FRACTION
                # Scale by condition: VCI3M 35 is the drought line, 100 is the best the
                # ward has ever looked. A ward just above the line carries far less.
                condition = max(0.0, (float(vci) - a.min_vci) / (100.0 - a.min_vci))
                tlu_year = usable_ha / HA_PER_TLU_YEAR * condition
                weekly_cap = round(tlu_year / 52.0 * 4, 1)   # a four-week stay
                if weekly_cap < 1:
                    continue
                payload.append((ward_id, f"{ward_name} rangeland (est.)",
                                round(float(vci), 1), weekly_cap, 0, week))

            cur.execute("DELETE FROM grazing_options WHERE week_start = %s", (week,))
            psycopg2.extras.execute_values(
                cur,
                """INSERT INTO grazing_options
                     (ward_id, area_name, score, weekly_tlu_cap, tlu_assigned, week_start)
                   VALUES %s""", payload)

            print(f"\n{len(payload)} grazing option(s) for the week of {week}")
            print(f"{'ward':<22}{'county':<14}{'VCI3M':>7}{'weekly cap (TLU)':>18}")
            for ward_id, name, vci, cap, _, _ in payload[:15]:
                cur.execute("SELECT ward_name, county FROM wards WHERE ward_id = %s",
                            (ward_id,))
                wn, cn = cur.fetchone()
                print(f"{wn:<22}{cn:<14}{vci:>7.1f}{cap:>18,.1f}")
            if len(payload) > 15:
                print(f"... and {len(payload) - 15} more")

            total = sum(p[3] for p in payload)
            print(f"\ntotal weekly capacity offered: {total:,.0f} TLU")
            print(f"  = about {total / 0.7:,.0f} cattle, or {total / 0.1:,.0f} shoats, "
                  f"or {total / 1.0:,.0f} camels")
            print(f"\n{DEMO_NOTE}.")
            print("Every area name ends in '(est.)' so an estimate is never mistaken "
                  "for a survey.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
