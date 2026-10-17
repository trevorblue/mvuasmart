"""Build collection points and a real lorry route from the dryer plan.

The gap this closes
-------------------
A5 allocated wards to dryer slots, but there was nothing to route BETWEEN: no pickup
locations existed, so "routing" was a table of times with no geography in it. A route has
to visit places, in an order, over a distance, or it is not a route.

Where the pickup locations come from
------------------------------------
Nobody publishes the markets, co-op stores and school yards where Kenyan farmers actually
bring grain. So each ward in the plan gets one collection point at its CENTROID, marked
`kind = 'ward_centroid'` and `is_derived = TRUE`.

That is an honest compromise rather than invented data. The centroid is a real computed
point - the middle of a real geoBoundaries polygon - so the distances and the visiting
order are true. What it is not is the spot a lorry should actually stop. Swap in a surveyed
market list and the numbers improve without a line of this code changing.

How the order is chosen
-----------------------
Nearest neighbour from the depot: go to the closest unvisited stop, repeat. It is not the
optimal tour, and it is chosen deliberately over an exact solver:

  * it is typically within about 25% of optimal, which is inside the error of using ward
    centroids in the first place - a better algorithm on worse geography is false
    precision;
  * it is explainable to a driver, who can see why each stop follows the last;
  * it degrades sensibly when a stop is added or dropped on the morning.

Distance is great-circle, then multiplied by ROAD_FACTOR, because lorries use roads. The
factor is a published typical ratio of road distance to straight-line distance, not a
guess, and it is recorded on the route so it can be replaced by a real routing service.

Usage:
  python standalone/jobs/build_routes.py
  python standalone/jobs/build_routes.py --date 2026-10-17
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from datetime import date

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402

# Road distance over straight-line distance. 1.3 is the usual reported ratio for rural
# road networks; it is on the route row so it can be audited or replaced.
ROAD_FACTOR = 1.3
LORRY_KMH = 40.0          # rural Kenyan roads with a loaded lorry
MINUTES_PER_STOP = 25.0   # weighing, loading, paperwork


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lon2) - float(lon1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ensure_points(cur) -> int:
    """One collection point per ward that appears in any dryer plan."""
    cur.execute("""
        INSERT INTO collection_points (ward_id, point_name, lat, lon, kind, is_derived,
                                       source)
        SELECT w.ward_id,
               w.ward_name || ' ward collection point',
               w.centroid_lat, w.centroid_lon, 'ward_centroid', TRUE,
               'ward centroid from geoBoundaries ADM3; not a surveyed market'
          FROM wards w
         WHERE w.ward_id IN (SELECT DISTINCT ward_id FROM dryer_plan)
           AND w.centroid_lat IS NOT NULL
        ON CONFLICT (ward_id, point_name) DO NOTHING
        RETURNING point_id""")
    made = len(cur.fetchall())
    cur.execute("SELECT COUNT(*) FROM collection_points")
    print(f"collection points: {cur.fetchone()[0]} total ({made} new), "
          f"all derived from ward centroids")
    return made


def build(cur, plan_date: str) -> dict:
    cur.execute("""
        SELECT p.site_id, p.site_name, p.ward_id, p.bags_allocated, p.uses_demo_data,
               p.demo_fields, c.point_id, c.lat AS plat, c.lon AS plon,
               d.dryer_id, d.lat AS dlat, d.lon AS dlon, d.tonnes_per_hour,
               w.ward_name
          FROM dryer_plan p
          JOIN wards w ON w.ward_id = p.ward_id
          JOIN collection_points c ON c.ward_id = p.ward_id
                                  AND c.kind = 'ward_centroid'
          JOIN dryers d ON d.site_id = p.site_id
         WHERE p.plan_date = %s
         ORDER BY p.site_id""", (plan_date,))
    rows = cur.fetchall()
    if not rows:
        return {"routes": 0, "stops": 0}

    cols = [c[0] for c in cur.description]
    recs = [dict(zip(cols, r)) for r in rows]

    by_site: dict = {}
    for r in recs:
        by_site.setdefault(r["site_id"], []).append(r)

    routes = stops_total = 0
    for site_id, stops in by_site.items():
        depot = stops[0]
        if depot["dlat"] is None or depot["dlon"] is None:
            print(f"  {site_id}: the depot has no coordinates, skipped")
            continue

        # Nearest neighbour from the depot.
        remaining = [s for s in stops if s["plat"] is not None]
        order, cur_lat, cur_lon, total = [], float(depot["dlat"]), float(depot["dlon"]), 0.0
        while remaining:
            nxt = min(remaining,
                      key=lambda s: haversine(cur_lat, cur_lon, s["plat"], s["plon"]))
            leg = haversine(cur_lat, cur_lon, nxt["plat"], nxt["plon"]) * ROAD_FACTOR
            total += leg
            order.append((nxt, round(leg, 2), round(total, 2)))
            cur_lat, cur_lon = float(nxt["plat"]), float(nxt["plon"])
            remaining.remove(nxt)

        # Back to the depot, because the grain has to get there.
        total += haversine(cur_lat, cur_lon, depot["dlat"], depot["dlon"]) * ROAD_FACTOR
        demo = any(s["uses_demo_data"] for s in stops)

        cur.execute("""INSERT INTO routes (dryer_id, route_date, status, total_km,
                                           uses_demo_data, notes)
                       VALUES (%s, %s, 'PLANNED', %s, %s, %s)
                       ON CONFLICT (dryer_id, route_date) DO UPDATE SET
                         total_km = EXCLUDED.total_km,
                         uses_demo_data = EXCLUDED.uses_demo_data,
                         notes = EXCLUDED.notes
                       RETURNING route_id""",
                    (depot["dryer_id"], plan_date, round(total, 2), demo,
                     f"nearest-neighbour order from {depot['site_name']}; "
                     f"great-circle x {ROAD_FACTOR} road factor; {LORRY_KMH:.0f} km/h; "
                     f"{MINUTES_PER_STOP:.0f} min per stop; stops are ward centroids, "
                     f"not surveyed markets"))
        route_id = cur.fetchone()[0]

        payload = []
        minutes = 0.0
        for i, (s, leg, cum) in enumerate(order, start=1):
            minutes += leg / LORRY_KMH * 60.0 + (MINUTES_PER_STOP if i > 1 else 0.0)
            payload.append((route_id, s["point_id"], i, s["ward_id"],
                            round(leg, 2), round(cum, 2),
                            float(s["bags_allocated"] or 0),
                            round(minutes, 1)))
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO route_stops (route_id, point_id, stop_order, ward_id,
                                        leg_km, cumulative_km, planned_bags, urgency)
               VALUES %s
               ON CONFLICT (route_id, point_id) DO UPDATE SET
                 stop_order = EXCLUDED.stop_order, leg_km = EXCLUDED.leg_km,
                 cumulative_km = EXCLUDED.cumulative_km,
                 planned_bags = EXCLUDED.planned_bags""",
            payload)

        routes += 1
        stops_total += len(payload)
        print(f"  {depot['site_name']}: {len(payload)} stops, {total:.1f} km round trip, "
              f"{minutes / 60:.1f} h driving and loading"
              + ("  [depot coordinates are demo data]" if demo else ""))

    return {"routes": routes, "stops": stops_total}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None,
                    help="plan date; defaults to the newest in dryer_plan")
    a = ap.parse_args()

    url = database_url()
    print(f"connecting to {redact(url)}")
    conn = psycopg2.connect(url)
    try:
        with conn, conn.cursor() as cur:
            ensure_points(cur)
            d = a.date
            if not d:
                cur.execute("SELECT MAX(plan_date) FROM dryer_plan")
                d = cur.fetchone()[0]
            if not d:
                sys.exit("No dryer plan to route. Run: "
                         "python data/models/dryer_booking.py --county uasin_gishu")
            d = str(d)
            print(f"\nrouting the plan for {d}")
            out = build(cur, d)
            print(f"\n{out['routes']} route(s), {out['stops']} stop(s)")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
