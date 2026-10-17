"""A5 routing: the lorry run, drawn on the map, stop by stop.

docs/ORACLE_APEX.md page 2 asked for an "interactive grid of tomorrow's stops" and a
"Plan tomorrow's routes" button. This is that, with the geography it was missing: the
depot, the ordered stops, the line between them, the distance of each leg and the time
the lorry arrives.

What is real here and what is not, stated once rather than implied:

  REAL   the ward boundaries and centroids (geoBoundaries ADM3)
  REAL   which wards are urgent, and in what order - that comes from A2, whose heavy-rain
         model is calibrated and measured
  REAL   the four NCPB depots and NCPB's published charge of 20 KES per moisture point
  DERIVED  the pickup locations. Nobody publishes where farmers actually bring grain, so
         each ward's stop sits at its centroid, marked kind = 'ward_centroid'
  DEMO   the depot coordinates, their throughput and their opening hours

So the ORDER of the run is trustworthy and the CLOCK on it is not. That is the honest
summary, and the page says so at the top rather than in a footnote.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import q

st.title("Tomorrow's lorry run")
st.caption("A5: which wards a dryer visits, in what order, over what distance.")

routes = q("""SELECT r.route_id, r.route_date, r.status, r.total_km, r.uses_demo_data,
                     r.notes, d.site_id, d.name AS depot, d.lat AS dlat, d.lon AS dlon,
                     d.operator_phone, d.demo_fields,
                     (SELECT COUNT(*) FROM route_stops s WHERE s.route_id = r.route_id)
                       AS stops,
                     (SELECT SUM(s.planned_bags) FROM route_stops s
                       WHERE s.route_id = r.route_id) AS bags
                FROM routes r JOIN dryers d ON d.dryer_id = r.dryer_id
               ORDER BY r.route_date DESC, r.total_km DESC""")

if routes.empty:
    st.info("""
No routes have been built yet. Two commands:

```
python data/models/dryer_booking.py --county uasin_gishu
python standalone/jobs/build_routes.py
```

The first allocates wards to dryer slots by A2 risk. The second creates a collection
point at each of those wards' centroids and orders them into a run.
""")
    st.stop()

dates = sorted(routes.route_date.unique(), reverse=True)
day = st.selectbox("Route date", dates)
day_routes = routes[routes.route_date == day]

k = st.columns(4)
k[0].metric("Routes", len(day_routes))
k[1].metric("Stops", int(day_routes.stops.sum()))
k[2].metric("Bags", f"{(day_routes.bags.sum() or 0):,.0f}")
k[3].metric("Total distance", f"{day_routes.total_km.sum():,.0f} km")

st.warning("""
**The order is real. The clock is not.** Which ward goes first comes from A2, the
calibrated heavy-rain model - that part is measured. The depot coordinates, throughput and
opening hours are demo data, and each stop sits at its ward's centroid rather than at a
surveyed market, because no such list is published. So treat the sequence as advice and
ring the depot before sending a lorry.
""", icon=":material/warning:")

pick = st.selectbox(
    "Route", day_routes.route_id.tolist(),
    format_func=lambda i: (
        f"{day_routes.loc[day_routes.route_id == i, 'depot'].iloc[0]}  -  "
        f"{int(day_routes.loc[day_routes.route_id == i, 'stops'].iloc[0])} stops, "
        f"{day_routes.loc[day_routes.route_id == i, 'total_km'].iloc[0]:.0f} km"))
r = day_routes[day_routes.route_id == pick].iloc[0]

stops = q("""SELECT s.stop_order, s.leg_km, s.cumulative_km, s.planned_bags,
                    s.urgency AS minutes_from_depot, c.point_name, c.lat, c.lon,
                    c.kind, c.is_derived, w.ward_name, w.county, w.ward_id,
                    p.probability AS a2_probability
               FROM route_stops s
               JOIN collection_points c ON c.point_id = s.point_id
               JOIN wards w ON w.ward_id = s.ward_id
               LEFT JOIN dryer_plan p ON p.ward_id = s.ward_id
                                     AND p.plan_date = :d AND p.site_id = :sid
              WHERE s.route_id = :r ORDER BY s.stop_order""",
         {"r": int(pick), "d": day, "sid": r.site_id})

if stops.empty:
    st.info("This route has no stops.")
    st.stop()

# ---- the map: depot, stops, and the line between them ----
import pydeck as pdk

path = [[float(r.dlon), float(r.dlat)]]
for _, s in stops.iterrows():
    path.append([float(s.lon), float(s.lat)])
path.append([float(r.dlon), float(r.dlat)])   # the grain has to come back

pts = stops.copy()
pts["label"] = pts.apply(
    lambda s: f"{int(s.stop_order)}. {s.ward_name} - {s.planned_bags:.0f} bags, "
              f"{s.cumulative_km:.0f} km in, arrives +{s.minutes_from_depot:.0f} min",
    axis=1)

depot = pd.DataFrame([{"lon": float(r.dlon), "lat": float(r.dlat),
                       "label": f"DEPOT: {r.depot}"}])

layers = [
    pdk.Layer("PathLayer", [{"path": path}], get_path="path",
              get_color=[33, 150, 243, 200], width_min_pixels=3),
    pdk.Layer("ScatterplotLayer", pts, get_position=["lon", "lat"],
              get_fill_color=[211, 47, 47, 200], get_radius=1800, pickable=True),
    pdk.Layer("ScatterplotLayer", depot, get_position=["lon", "lat"],
              get_fill_color=[25, 118, 33, 230], get_radius=3200, pickable=True),
    pdk.Layer("TextLayer", pts, get_position=["lon", "lat"],
              get_text="stop_order", get_size=15, get_color=[255, 255, 255],
              get_alignment_baseline="'center'"),
]

st.pydeck_chart(pdk.Deck(
    layers=layers,
    initial_view_state=pdk.ViewState(
        latitude=float(pts.lat.astype(float).mean()),
        longitude=float(pts.lon.astype(float).mean()), zoom=8.4),
    map_style="road",
    tooltip={"text": "{label}"}), height=520)

st.markdown(
    "<span style='background:#196821;color:#fff;padding:2px 8px;border-radius:3px;"
    "font-size:12px'>depot</span> &nbsp; "
    "<span style='background:#D32F2F;color:#fff;padding:2px 8px;border-radius:3px;"
    "font-size:12px'>collection point, numbered in visiting order</span> &nbsp; "
    "<span style='background:#2196F3;color:#fff;padding:2px 8px;border-radius:3px;"
    "font-size:12px'>the run</span>", unsafe_allow_html=True)

st.divider()
st.subheader("The run, stop by stop")

show = stops[["stop_order", "ward_name", "county", "a2_probability", "planned_bags",
              "leg_km", "cumulative_km", "minutes_from_depot", "kind"]]
st.dataframe(
    show, width="stretch", hide_index=True,
    column_config={
        "stop_order": st.column_config.NumberColumn("#"),
        "ward_name": st.column_config.TextColumn("ward"),
        "a2_probability": st.column_config.ProgressColumn(
            "A2 heavy-rain risk", min_value=0.0, max_value=1.0, format="%.3f",
            help="Why this ward is on the run at all. Higher goes earlier."),
        "planned_bags": st.column_config.NumberColumn("bags"),
        "leg_km": st.column_config.NumberColumn("leg km"),
        "cumulative_km": st.column_config.NumberColumn("km so far"),
        "minutes_from_depot": st.column_config.NumberColumn("arrives (min)"),
        "kind": st.column_config.TextColumn(
            "point type", help="ward_centroid means the ward's geometric centre, not a "
                               "surveyed market."),
    })

c = st.columns(4)
c[0].metric("Round trip", f"{r.total_km:,.1f} km")
c[1].metric("Last stop at", f"+{stops.minutes_from_depot.max():.0f} min")
c[2].metric("Bags on this run", f"{stops.planned_bags.sum():,.0f}")
# NCPB publishes 20 KES per moisture point per 50 kg bag; three points is the usual
# 16% to 13% drop that A3 asks for.
c[3].metric("Drying revenue at 3 points",
            f"KES {stops.planned_bags.sum() * 20 * 3:,.0f}",
            help="NCPB's published 20 KES per moisture point per bag, three points.")

st.caption(f"Depot phone {r.operator_phone or 'not published'}  ·  "
           f"status {r.status}")

with st.expander("How the order was computed, and why not optimally"):
    st.markdown(f"""
`{r.notes}`

**Nearest neighbour, on purpose.** From the depot, go to the closest unvisited stop and
repeat. It is not the shortest possible tour.

An exact solver was not used because it would be false precision: nearest neighbour lands
within roughly 25% of optimal, and the stops themselves are ward centroids rather than
real markets, so the geography is already looser than the algorithm. A better algorithm on
worse geography buys nothing. It is also explainable to a driver, and it degrades sensibly
when a stop is added or dropped on the morning.

**Distance** is great-circle multiplied by a road factor of **1.3**, the usual reported
ratio of road to straight-line distance on rural networks, because lorries use roads.
Speed **40 km/h**, **25 minutes** per stop for weighing, loading and paperwork.

**What would make this real:** a surveyed list of collection points, and a routing service
for actual road distances. Both change the data, not this code.
""")

st.divider()
st.subheader("Collection points on file")
cps = q("""SELECT c.point_id, w.county, w.ward_name, c.point_name, c.kind,
                  c.is_derived, c.lat, c.lon, c.source
             FROM collection_points c JOIN wards w ON w.ward_id = c.ward_id
            ORDER BY w.county, w.ward_name""")
st.dataframe(cps, width="stretch", hide_index=True,
             column_config={"is_derived": st.column_config.CheckboxColumn(
                 "derived, not surveyed"),
                 "source": st.column_config.TextColumn("where it came from",
                                                       width="large")})
st.caption(f"{int(cps.is_derived.sum())} of {len(cps)} are derived from ward centroids. "
           "Replacing them with a surveyed market list is a data change, not a code "
           "change.")
