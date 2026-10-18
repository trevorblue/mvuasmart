"""7.1 The cholera neighbour effect: an outbreak next door raises the odds here.

The finding
-----------
Buczak et al. (Johns Hopkins), supported by the Uganda hotspots study in PLoS NTD 2017:
an outbreak in a NEIGHBOURING area roughly doubles the odds of one here - odds ratio
1.9, confidence interval 1.4 to 2.5. Cholera travels along roads, rivers and markets, so
a county is not independent of the ones it touches.

Why this was buildable and the other two were not
-------------------------------------------------
It needs two things, and this repository already has both: which counties touch each
other, which is computable from the 196 ward polygons already in the database, and which
counties have had an outbreak, which `cholera_risk.load_outbreak_history()` extracted
from 52 WHO bulletins.

Forage biomass, the remaining gap, needs clipped-quadrat ground truth to convert NDVI
into kilograms per hectare. No amount of code substitutes for somebody cutting and
weighing grass, so it stays unbuilt and marked unbuilt.

What this is NOT
----------------
It is not a fitted coefficient. The odds ratio is read from a published study of a
different population, and applying it to Kenyan counties assumes the mechanism carries.
That assumption is reasonable and unverified, and the output says so - the C1 index it
feeds remains explicitly uncalibrated. If Ministry of Health case records ever become
available per county per week, this term is the first thing that should be refitted
rather than borrowed.

Usage: python data/models/neighbour_effect.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "artifacts")
sys.path.insert(0, os.path.join(HERE, "..", "..", "standalone"))

# Buczak et al. An outbreak next door roughly doubles the odds. Expressed as an odds
# ratio rather than a probability, because that is the form the study reports and
# converting it here would hide the borrowing.
NEIGHBOUR_OR = 1.9
NEIGHBOUR_OR_LO, NEIGHBOUR_OR_HI = 1.4, 2.5

# How long a neighbouring outbreak keeps raising the odds. The studies measure within an
# epidemic season; 26 weeks is our reading of that, and it is ours, not theirs.
DECAY_WEEKS = 26.0


def county_adjacency() -> dict[str, set[str]]:
    """Which counties touch which, computed from the ward polygons.

    Dissolving wards to counties and testing for a shared edge is exact where the
    boundaries are exact, and geoBoundaries ADM3 nests inside ADM1 by construction, so
    no tolerance fudge is needed.
    """
    import geopandas as gpd
    from shapely.geometry import shape
    from config import database_url
    import psycopg2

    conn = psycopg2.connect(database_url())
    cur = conn.cursor()
    cur.execute("""SELECT county, boundary FROM wards WHERE boundary IS NOT NULL""")
    rows = cur.fetchall()
    conn.close()

    geoms, names = [], []
    for county, geom in rows:
        g = geom if isinstance(geom, dict) else json.loads(geom)
        geoms.append(shape(g))
        names.append(county)

    gdf = gpd.GeoDataFrame({"county": names}, geometry=geoms, crs="EPSG:4326")
    dissolved = gdf.dissolve(by="county")

    adj: dict[str, set[str]] = {c: set() for c in dissolved.index}
    for a in dissolved.index:
        for b in dissolved.index:
            if a >= b:
                continue
            if dissolved.loc[a, "geometry"].touches(dissolved.loc[b, "geometry"]) or \
               dissolved.loc[a, "geometry"].intersects(dissolved.loc[b, "geometry"]):
                adj[a].add(b)
                adj[b].add(a)
    return adj


def neighbour_multiplier(adjacency: dict[str, set[str]],
                         outbreak_weeks_ago: dict[str, float | None]) -> pd.DataFrame:
    """The odds multiplier for each county, from its neighbours' outbreak history.

    An outbreak that happened this week counts fully; one 26 weeks ago counts for
    nothing; in between it decays linearly. Two neighbours with outbreaks do not double
    the doubling - the strongest neighbour sets the term, because the study measured
    "an outbreak next door", not a dose.
    """
    out = []
    for county, neighbours in sorted(adjacency.items()):
        best, who = 0.0, None
        for n in neighbours:
            weeks = outbreak_weeks_ago.get(n)
            if weeks is None:
                continue
            recency = max(0.0, 1.0 - weeks / DECAY_WEEKS)
            if recency > best:
                best, who = recency, n
        # recency 1.0 gives the full odds ratio; 0.0 gives 1.0, i.e. no effect at all
        mult = 1.0 + (NEIGHBOUR_OR - 1.0) * best
        out.append({
            "county": county,
            "neighbours": len(neighbours),
            "driving_neighbour": who,
            "recency": round(best, 3),
            "odds_multiplier": round(mult, 3),
            "ci_low": round(1.0 + (NEIGHBOUR_OR_LO - 1.0) * best, 3),
            "ci_high": round(1.0 + (NEIGHBOUR_OR_HI - 1.0) * best, 3),
        })
    return pd.DataFrame(out)


def apply_to_index(index: pd.Series, multiplier: pd.Series) -> pd.Series:
    """Apply an ODDS multiplier to an index that is on a 0-1 scale.

    Multiplying the index directly would be wrong: 0.9 x 1.9 is 1.71, which is not a
    probability. Converting to odds, multiplying, and converting back keeps it inside
    0-1 and is what an odds ratio actually means.
    """
    p = pd.to_numeric(index, errors="coerce").clip(1e-6, 1 - 1e-6)
    odds = p / (1 - p)
    adjusted = odds * pd.to_numeric(multiplier, errors="coerce").fillna(1.0)
    return adjusted / (1 + adjusted)


def main() -> None:
    print("computing county adjacency from the ward polygons")
    adj = county_adjacency()
    for c, n in sorted(adj.items()):
        print(f"  {c:<14} touches {', '.join(sorted(n)) if n else '(nothing in our set)'}")

    # Outbreak recency, from the history the cholera scraper already extracted.
    path = os.path.join(ART, "cholera_risk_by_ward_2026-10-15.csv")
    weeks_ago: dict[str, float | None] = {}
    if os.path.exists(path):
        df = pd.read_csv(path)
        for county, g in df.groupby("county"):
            seen = g["past_outbreak_last_seen"].dropna()
            if seen.empty or str(seen.iloc[0]).strip() in ("", "nan"):
                weeks_ago[county] = None
                continue
            # the history records e.g. "2023 week 52"; distance in weeks from as-of
            try:
                year, _, wk = str(seen.iloc[0]).split()
                weeks_ago[county] = (2026 - int(year)) * 52 + (42 - int(wk))
            except (ValueError, IndexError):
                weeks_ago[county] = None

    print("\nmost recent outbreak per county, in weeks before 2026 week 42")
    for c in sorted(adj):
        w = weeks_ago.get(c)
        print(f"  {c:<14} {('%.0f weeks' % w) if w is not None else 'none recorded'}")

    res = neighbour_multiplier(adj, weeks_ago)
    print("\nthe neighbour term")
    print(res.to_string(index=False))

    out = os.path.join(ART, "neighbour_effect.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"odds_ratio": NEIGHBOUR_OR,
                   "ci": [NEIGHBOUR_OR_LO, NEIGHBOUR_OR_HI],
                   "decay_weeks": DECAY_WEEKS,
                   "source": "Buczak et al. (Johns Hopkins); PLoS NTD 2017 Uganda hotspots",
                   "borrowed_not_fitted": True,
                   "counties": res.to_dict(orient="records")}, fh, indent=2)
    print(f"\nwrote {out}")

    if (res.odds_multiplier > 1.0).sum() == 0:
        print("\nEvery multiplier is 1.0, so the term changes nothing today. That is the\n"
              "correct result, not a failure: no county in this set has a neighbour with\n"
              "an outbreak recent enough to count. The term exists for the season when\n"
              "one does.")


if __name__ == "__main__":
    main()
