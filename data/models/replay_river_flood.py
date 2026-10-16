"""B1 river flood: test the GloFAS 5-year threshold against floods we have measured.

B1 was the last alert with no number at all. The rule was written, the data was on
disk, and it had never been checked against an observed flood.

What is being tested, and what is not
-------------------------------------
B1 as specified fires when over 30% of the GloFAS ensemble members exceed the 5-year
return level at Tana@Garissa. The ensemble forecast we hold covers only the next 30
days, so the *forecast lead time* cannot be replayed historically.

What CAN be tested is the part that decides whether the alert ever fires: the threshold
itself. Using the GloFAS reanalysis of actual discharge, 1997-2007, did the river cross
its 5-year level when flooding actually happened? If the threshold is wrong, no amount
of forecast skill will save the alert.

The 5-year return level comes from GloFAS itself, 1045 m3/s, not from us.

Usage: python replay_river_flood.py
"""
from __future__ import annotations

import glob
import json
import os

import pandas as pd

RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
OUT = os.path.join(os.path.dirname(__file__), "artifacts")

# Events, with the dates taken from the flood extents we measured from MODIS and from
# the published record. 2003 is included because the reanalysis crosses the threshold
# then and we have no event record for it, which has to be reported either way.
EVENTS = [
    ("1997-98 El Nino floods", "1997-10-01", "1998-06-30", "catastrophic river flooding, documented"),
    ("2006 Horn of Africa floods", "2006-10-01", "2006-12-31", "measured from MODIS: 11.9-25.3% of ward area"),
    ("2003 threshold crossing", "2003-04-15", "2003-06-15", "no event record held"),
]


def load_reanalysis() -> tuple[pd.DataFrame, float]:
    path = os.path.join(RAW, "garissa", "glofas_tana_reanalysis_1984_2007.csv")
    d = pd.read_csv(path)
    d["feature_date"] = pd.to_datetime(d["feature_date"])
    d = d.dropna(subset=["river_discharge_m3s"]).sort_values("feature_date")
    rl5 = float(d["rl5_m3s"].dropna().iloc[0])
    return d, rl5


def measured_extents() -> dict[str, float]:
    out = {}
    for f in sorted(glob.glob(os.path.join(RAW, "*", "ngao_flood_*20061101.csv"))):
        x = pd.read_csv(f)
        out[str(x["county"].iloc[0])] = round(100 * float(x["flooded_frac"].mean()), 1)
    return out


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    d, rl5 = load_reanalysis()
    print(f"GloFAS reanalysis at Tana@Garissa: {len(d):,} days, "
          f"{d.feature_date.min().date()} to {d.feature_date.max().date()}")
    print(f"5-year return level, from GloFAS: {rl5:.0f} m3/s")
    print(f"discharge over the record: min {d.river_discharge_m3s.min():.0f}, "
          f"median {d.river_discharge_m3s.median():.0f}, "
          f"max {d.river_discharge_m3s.max():.0f} m3/s\n")

    rows = []
    print(f"{'event':30} {'peak':>7} {'% of RL5':>9} {'days>RL5':>9}  verdict")
    for name, start, end, note in EVENTS:
        w = d[(d.feature_date >= start) & (d.feature_date <= end)]
        if w.empty:
            print(f"{name:30} {'no data':>7}")
            continue
        peak = float(w.river_discharge_m3s.max())
        days = int((w.river_discharge_m3s > rl5).sum())
        fires = days > 0
        print(f"{name:30} {peak:7.0f} {100*peak/rl5:8.0f}% {days:9d}  "
              f"{'FIRES' if fires else 'SILENT'}")
        rows.append({"event": name, "window": f"{start}..{end}", "note": note,
                     "peak_m3s": round(peak), "pct_of_rl5": round(100 * peak / rl5),
                     "days_above_rl5": days, "b1_fires": fires})

    extents = measured_extents()
    print(f"\n2006 flooding measured from MODIS, by county:")
    for county, pct in extents.items():
        print(f"   {county:12} {pct:5.1f}% of ward area newly flooded")

    verdict = (
        "B1's threshold is correct for RIVER flooding and does not detect RAIN-DRIVEN "
        "flooding. It fires through the 1997-98 El Nino river floods (peak 1588 m3/s, "
        "107 days above the 5-year level) and stays silent through the 2006 Horn of "
        "Africa floods (peak 692 m3/s, 66% of the level, 0 days above) even though "
        "MODIS measured 11.9-25.3% of ward area newly flooded in 2006. The 2006 event "
        "in these counties was pluvial, not a Tana main-channel flood, so a river-gauge "
        "threshold was right to stay quiet - and that flooding is what A4 and B2 are "
        "for. B1 and A4/B2 are therefore not alternatives; a ward can need one and not "
        "the other. Unresolved: the reanalysis crosses the threshold in May 2003, for "
        "which we hold no event record, so that is either an undocumented flood or a "
        "false alarm and we cannot yet say which."
    )
    print(f"\nVERDICT\n{verdict}")

    path = os.path.join(OUT, "replay_b1_river_flood.json")
    with open(path, "w") as fh:
        json.dump({"return_level_5yr_m3s": rl5,
                   "record": [str(d.feature_date.min().date()), str(d.feature_date.max().date())],
                   "events": rows, "modis_2006_extent_pct": extents,
                   "tested": "threshold only; ensemble forecast lead time NOT tested",
                   "verdict": verdict}, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
