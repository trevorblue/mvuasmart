"""Page 1: the ward risk map. The home page, for all officers.

docs/ORACLE_APEX.md page 1: a polygon layer coloured by decision, with select lists for
service and alert type and a date picker. All four are here.

The layout answers before it explains, which is the order an officer needs at 06:30:

  masthead      the question this page answers, in a sentence
  hero          the one number that decides whether to read further
  tile band     the supporting figures, as a comparable set
  map           full width, the instrument
  two charts    where the risk is, and whether the model is discriminating at all
  tables        the detail, last

Exactly one hero figure per view, per the figure contract. The tiles are a band split by
hairlines rather than a row of cards, so the numbers can be compared instead of each
sitting in its own box.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from common import (DECISION_COLOUR, SEQ_BLUE, decision_bar, hero, latest_score_date,
                    masthead, note, probability_hist, q, risk_table, section,
                    sidebar_filters, tile_band, ward_map, where_clause)

f = sidebar_filters("p1")
where, params = where_clause(f)

rows = q(f"""
    SELECT DISTINCT ON (ward_id, alert_type)
           ward_id, ward_name, county, lat, lon, boundary_geojson, area_km2,
           service, alert_type, alert_name, hazard, score_date, probability,
           confidence_pct, confidence_basis, decision, abstain_reason,
           model_version, validation, is_demo
      FROM v_ward_risk_map
     WHERE {where}
     ORDER BY ward_id, alert_type, score_date DESC""", params)

latest = latest_score_date()
from datetime import date
age = (date.today() - latest).days if latest else None

masthead(
    "Ward risk map",
    "Which wards need an instruction sent today, and which can be left alone.",
    [("Scored", str(latest) if latest else "no data"),
     ("Age", f"{age} day{'' if age == 1 else 's'}" if age is not None else "-"),
     ("Wards", f"{rows.ward_id.nunique() if not rows.empty else 0}"),
     ("County", f.get("county") or "All Kenya")])

if rows.empty:
    note("No scored rows match these filters. Widen the date or the county in the "
         "sidebar.")
    st.stop()

if age is not None and age > 2:
    note(f"<strong>Stale.</strong> The newest scoring is {latest}, {age} days old. Run "
         f"the daily job before acting on anything here.", DECISION_COLOUR["WATCH"])

act = int((rows.decision == "ACT").sum())
watch = int((rows.decision == "WATCH").sum())
abstain = int((rows.decision == "ABSTAIN").sum())
quiet = int((rows.decision == "NONE").sum())

# A fortnight of ACT counts, so the hero number has somewhere to sit. One figure with no
# history behind it is a number; with history it is a direction.
trend = q("""SELECT score_date, COUNT(*) FILTER (WHERE decision = 'ACT') AS act
               FROM risk_scores
              WHERE is_replay = FALSE AND COALESCE(is_demo, FALSE) = FALSE
              GROUP BY score_date ORDER BY score_date DESC LIMIT 12""")

hero(act, "Wards needing action now",
     "Each one is an SMS waiting for an officer to approve it."
     if act else "Nothing is at ACT. Most days that is the right answer.",
     DECISION_COLOUR["ACT"] if act else DECISION_COLOUR["NONE"],
     trend=trend.sort_values("score_date")["act"].tolist() if len(trend) > 1 else None)

tile_band([
    {"label": "Get ready", "value": watch, "note": "at WATCH: prepare, do not act",
     "accent": DECISION_COLOUR["WATCH"]},
    {"label": "Abstaining", "value": abstain,
     "note": "the model refuses, with a reason",
     "accent": DECISION_COLOUR["ABSTAIN"]},
    {"label": "Quiet", "value": quiet, "note": "conditions normal, nothing sent",
     "accent": DECISION_COLOUR["NONE"]},
    {"label": "Alert types", "value": int(rows.alert_type.nunique()),
     "note": f"of 13 defined, over {rows.county.nunique()} counties",
     "accent": SEQ_BLUE[4]},
])

# A ward can hold several decisions at once and the map paints one colour. It paints the
# worst, which is the only honest choice: a ward at ACT for floods is not quiet because
# its drought alert is.
rank = {"ACT": 0, "WATCH": 1, "ABSTAIN": 2, "NONE": 3}
if f.get("alert_type"):
    to_draw = rows
    sub = f"Showing {f['alert_type']} on its own."
else:
    to_draw = (rows.assign(_r=rows.decision.map(rank).fillna(9))
                   .sort_values("_r").drop_duplicates("ward_id").drop(columns="_r"))
    sub = ("Each ward is painted by its most urgent alert. Choose one alert in the "
           "sidebar to see that one alone.")

section("Where it is", sub)
ward_map(to_draw, height=620, key="p11")

c1, c2 = st.columns([3, 2], gap="large")
with c1:
    section("Risk by county",
            "One bar per county, split by decision. A tall, mostly quiet bar means wide "
            "coverage and a calm week, not missing data.")
    decision_bar(to_draw, by="county", height=270)
with c2:
    section("Is the model discriminating?",
            "If every ward scored alike, the map would be a flat colour and the model "
            "would be telling you nothing. A spread means it separates wards.")
    probability_hist(rows, height=270)

acting = rows[rows.decision.isin(["ACT", "WATCH"])].sort_values(
    ["decision", "probability"], ascending=[True, False])
section(f"{len(acting)} alert{'' if len(acting) == 1 else 's'} live" if len(acting)
        else "Nothing live",
        "Sorted most urgent first. The validation column is how that alert type was "
        "tested, or a statement that it was not."
        if len(acting) else
        "No ward is at ACT or WATCH under these filters.")
if len(acting):
    risk_table(acting)

with st.expander(f"Every scored row ({len(rows)}), including the quiet ones"):
    risk_table(rows)

ab = rows[rows.decision == "ABSTAIN"]
if not ab.empty:
    with st.expander(f"{len(ab)} ward(s) abstaining, and why"):
        risk_table(ab, ["county", "ward_name", "alert_type", "abstain_reason"])
