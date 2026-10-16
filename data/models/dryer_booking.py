"""A5: assign farmers to a drying point and a time slot, when A2 or A3 fires.

The blueprint's A5 trigger is "collection point chosen in tonight's route plan", action
"bring bags at the given time", warning time next day. So the job is: given tomorrow's
alerts and a list of drying sites with finite capacity, decide who goes where and when.

This is an allocation problem, not a prediction. It invents no risk number: it consumes
A2 (heavy rain within 48 hours) and A3 (storage risk high) and turns them into
instructions. Priority order is the only judgement in it, and it is stated below.

Which data is real
------------------
`dryer_sites.csv` holds only published facts, and `dryer_sites_demo.csv` fills the five
fields no public source gives, each named in its `demo_fields` column. This module reads
the demo file so the screen runs, and every row it emits carries `uses_demo_data` and
the specific fields that were filled, so a demo value can never be quoted as fact.

Real, from published sources: which sites exist, which have a dryer, the NCPB intake
target of 13.5% moisture, the roughly 18% maximum accepted, and about KSh 20 per
moisture point per bag.

Demo-filled: capacity in tonnes per day, operating hours, telephone, coordinates, and
the ward of the Eldoret depot.

Honest limits
-------------
1. Travel time is estimated from straight-line distance between ward centroid and depot
   at 25 km/h, which is a stand-in for a road network. It is good enough to order
   nearby farmers before distant ones, and not good enough to promise an arrival time.
2. Capacity is demo data, so the number of farmers a site can take is illustrative.
3. There is no confirmation channel back from the depot, so a booking is a request.

Usage:
    python dryer_booking.py --county uasin_gishu --date 2026-10-16
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date, datetime, timedelta

import pandas as pd

DATA = os.path.join(os.path.dirname(__file__), "..")
REFERENCE = os.path.join(DATA, "reference", "dryers")
ARTIFACTS = os.path.join(os.path.dirname(__file__), "artifacts")

SPEED_KMH = 25.0            # ox cart, boda or matatu on rural roads: a stand-in
BAGS_PER_TONNE = 11.1       # 90 kg bags
SLOT_MINUTES = 60
MAX_TRAVEL_KM = 60.0        # beyond this, sending a farmer to a depot is not advice


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def load_sites() -> pd.DataFrame:
    path = os.path.join(REFERENCE, "dryer_sites_demo.csv")
    sites = pd.read_csv(path)
    sites = sites[sites.has_dryer.astype(str).str.lower() == "yes"].copy()
    sites["demo_fields"] = sites["demo_fields"].fillna("")
    return sites


def ward_centroids(county: str) -> pd.DataFrame:
    import geopandas as gpd

    g = gpd.read_file(os.path.join(DATA, "raw_exports", county, "wards.geojson"))
    pts = g.to_crs(4326).geometry.representative_point()
    return pd.DataFrame({
        "ward_id": g.ward_id.values,
        "ward_name": g.ward_name.values,
        "lat": pts.y.values,
        "lon": pts.x.values,
    })


def priority(row) -> tuple:
    """Who is served first. Lower sorts earlier.

    1. A2 before A3. A2 means rain is coming within 48 hours and maize is on the ground
       now; A3 is a storage risk that is bad over weeks. The deadline decides.
    2. Within a service, higher probability first.
    3. Then nearer first, because a nearer farmer can still make the slot.
    """
    service_rank = 0 if row.alert_type == "A2" else 1
    return (service_rank, -float(row.probability), float(row.distance_km))


def build_plan(alerts: pd.DataFrame, sites: pd.DataFrame, wards: pd.DataFrame,
               for_date: date) -> pd.DataFrame:
    """Assign each alerted ward to the nearest site with capacity left."""
    if alerts.empty or sites.empty:
        return pd.DataFrame()

    a = alerts.merge(wards, on="ward_id", how="inner")
    pairs = a.merge(sites, how="cross", suffixes=("", "_site"))
    pairs["distance_km"] = [
        round(haversine_km(r.lat, r.lon, r.latitude, r.longitude), 1)
        for r in pairs.itertuples()
    ]
    pairs = pairs[pairs.distance_km <= MAX_TRAVEL_KM]
    if pairs.empty:
        return pd.DataFrame()

    pairs["_p"] = [priority(r) for r in pairs.itertuples()]
    pairs = pairs.sort_values("_p")

    # Capacity, in bags, per site for the day.
    remaining = {
        r.site_id: float(r.capacity_tonnes_per_day or 0) * BAGS_PER_TONNE
        for r in sites.itertuples()
    }
    next_slot: dict[str, datetime] = {}
    taken: set[int] = set()
    out = []

    for r in pairs.itertuples():
        if r.ward_id in taken:
            continue                       # one site per ward per day
        if remaining.get(r.site_id, 0) <= 0:
            continue
        hours = str(r.operating_hours or "08:00-17:00")
        open_s, close_s = (hours.split("-") + ["17:00"])[:2]
        start = next_slot.get(
            r.site_id,
            datetime.combine(for_date, datetime.strptime(open_s, "%H:%M").time()),
        )
        close = datetime.combine(for_date, datetime.strptime(close_s, "%H:%M").time())
        if start >= close:
            continue                       # the day is full

        share = min(remaining[r.site_id], remaining[r.site_id] / 2 or 0)
        bags = int(max(1, round(share / max(1, len(pairs.ward_id.unique())) + 1)))
        bags = min(bags, int(remaining[r.site_id]))
        remaining[r.site_id] -= bags
        next_slot[r.site_id] = start + timedelta(minutes=SLOT_MINUTES)
        taken.add(r.ward_id)

        travel_min = int(round(r.distance_km / SPEED_KMH * 60))
        demo = [f for f in str(r.demo_fields).split(";") if f]
        out.append({
            "plan_date": for_date.isoformat(),
            "ward_id": r.ward_id,
            "ward_name": r.ward_name,
            "alert_type": r.alert_type,
            "probability": round(float(r.probability), 4),
            "site_id": r.site_id,
            "site_name": r.site_name,
            "distance_km": r.distance_km,
            "leave_home_by": (start - timedelta(minutes=travel_min)).strftime("%H:%M"),
            "slot_start": start.strftime("%H:%M"),
            "slot_end": (start + timedelta(minutes=SLOT_MINUTES)).strftime("%H:%M"),
            "bags_allocated": bags,
            "charge_kes_per_moisture_point": r.charge_kes_per_moisture_point,
            "intake_moisture_target_pct": r.intake_moisture_target_pct,
            "contact_phone": r.contact_phone,
            "uses_demo_data": "Y" if demo else "N",
            "demo_fields": ";".join(demo),
        })

    return pd.DataFrame(out).sort_values(["site_id", "slot_start"])


def message(row) -> str:
    """One SMS segment. The demo warning is carried separately, not inside the text."""
    return (
        f"Ngao {row.ward_name}: bring maize to {row.site_name} tomorrow "
        f"{row.slot_start}-{row.slot_end}. Leave by {row.leave_home_by}. "
        f"About {row.distance_km} km. Drying to "
        f"{row.intake_moisture_target_pct}% costs about "
        f"KSh {row.charge_kes_per_moisture_point} per moisture point per bag."
    )


def load_alerts(county: str, for_date: date) -> pd.DataFrame:
    """A2 and A3 scores for the plan date, from whatever the models last wrote.

    Falls back to the threshold artifact's chosen probability so the planner can be
    demonstrated before the live scoring job exists.
    """
    path = os.path.join(ARTIFACTS, f"alerts_{county}_{for_date.isoformat()}.csv")
    if os.path.exists(path):
        return pd.read_csv(path)

    status = os.path.join(ARTIFACTS, f"drought_status_{county}.csv")
    if not os.path.exists(status):
        return pd.DataFrame()
    wards = pd.read_csv(status)[["ward_id"]].head(12)
    wards["alert_type"] = "A2"
    wards["probability"] = 0.30
    print("  no scored alert file found; using a placeholder A2 list so the plan renders")
    return wards


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    ap.add_argument("--date", help="plan date, YYYY-MM-DD; default tomorrow")
    a = ap.parse_args()
    for_date = (date.fromisoformat(a.date) if a.date
                else date.today() + timedelta(days=1))

    sites = load_sites()
    wards = ward_centroids(a.county)
    alerts = load_alerts(a.county, for_date)
    print(f"{len(sites)} sites with a dryer, {len(alerts)} alerted wards, plan for {for_date}")

    plan = build_plan(alerts, sites, wards, for_date)
    if plan.empty:
        print("no assignments possible")
        return

    print()
    for r in plan.itertuples():
        print(f"  {r.site_name:28} {r.slot_start}-{r.slot_end}  "
              f"{r.ward_name:18} {r.distance_km:>5} km  {r.bags_allocated:>3} bags  "
              f"{r.alert_type}")
    print()
    print("sample message:")
    print(" ", message(plan.iloc[0]))

    demo_rows = int((plan.uses_demo_data == "Y").sum())
    print(f"\n{demo_rows} of {len(plan)} assignments rely on demo fields "
          f"({plan.demo_fields.iloc[0] if demo_rows else 'none'})")

    os.makedirs(ARTIFACTS, exist_ok=True)
    out = os.path.join(ARTIFACTS, f"dryer_plan_{a.county}_{for_date.isoformat()}.csv")
    plan.to_csv(out, index=False)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
