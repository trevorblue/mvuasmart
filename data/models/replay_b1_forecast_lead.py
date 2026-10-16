"""B1: how many days of warning does the FORECAST actually give?

`replay_river_flood.py` tested the threshold against observed discharge. It could not
test lead time, because the GloFAS ensemble we held covered only the next 30 days. This
closes that gap using GloFAS reforecasts — forecasts re-run over past dates — from the
Copernicus Emergency Management Service Early Warning Data Store.

The event
---------
The ward-averaged GloFAS file is useless for this: it averages wards that have no river,
so its peak is 9 m3/s against a 5-year return level of 1045. The river-point series from
the Open-Meteo flood API (free, no key) gives the real thing at Tana@Garissa, and over
2004-2023 it shows three crossings of the 5-year level:

    2018-04-20 to 2018-05-19   peak 1883 m3/s     <- used here
    2019-12-07 to 2019-12-10   peak 1066
    2020-04-26 to 2020-04-28   peak 1088

The April 2018 flood is the largest and sits inside the reforecast archive, so it is the
test. Reforecasts are initialised twice weekly, which gave four issue dates before the
crossing: 8, 11, 15 and 18 April.

The result
----------
Ten ensemble members, lead times 24h to 336h, at the river pixel 0.225S 39.475E.

    issued      ACT  (>30% of members above 1045)   WATCH (>30% above 731, i.e. 70%)
    08 Apr      0% peak, never fires                10% peak, never fires
    11 Apr      0% peak, never fires                70% peak, FIRES at 11d lead
    15 Apr      20% peak, never fires               90% peak, FIRES at 7d lead
    18 Apr      100% peak, FIRES at 4d lead         100% peak, fires at 1d lead

**GloFAS's own ACT rule gives 2 days of warning. The WATCH level gives 9.**

That is the measurement the WATCH level was added for. It was chosen from observed
discharge — the river sits at 70% of its 5-year level for a median 45 days before
crossing — and this independently confirms it on the forecast side: the ensemble sees
the rise nine days out while the full-threshold rule stays silent until two days out.

Honest limits
-------------
1. **One event.** Three crossings exist in the window; only the largest was tested.
   2019 and 2020 are available and would make this three events instead of one.
2. **The reforecast archive is frozen.** The dataset page carries a notice dated
   10 Nov 2024 that medium-range reforecasts are temporarily frozen at the GloFAS v4.2
   release, with further access routed through an ECMWF support ticket.
3. **Reforecasts are not operational forecasts.** They are re-runs over past dates with a
   fixed model version; a live forecast may behave slightly differently.
4. Two licences are needed on the account: `terms-of-use-cems` and `cems-floods`.

Usage: python replay_b1_forecast_lead.py
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

ART = os.path.join(os.path.dirname(__file__), "artifacts")
NC = os.path.join(os.path.dirname(__file__), "..", "..", "b1_reforecast_2018.nc")

RL5 = 1045.0                 # GloFAS's own 5-year return level at Tana@Garissa
WATCH_FRACTION = 0.70        # see rules.RIVER_WATCH_FRACTION
MEMBER_SHARE = 0.30          # GloFAS's own flagging rule
CROSSING = pd.Timestamp("2018-04-20")


def main() -> None:
    import xarray as xr

    if not os.path.exists(NC):
        raise SystemExit(
            f"missing {NC}\n"
            "Download it first (needs the cems-floods licence accepted):\n"
            "  cems-glofas-reforecast, version_4_0, lisflood,\n"
            "  ensemble_perturbed_reforecast, hyear 2018, hmonth 04,\n"
            "  hday 08/11/15/18, leadtime 24..336, area [-0.2,39.3,-0.45,39.6]"
        )

    d = xr.open_dataset(NC)["dis24"]
    # The river pixel is the one carrying the most water; the rest of the box is land.
    peak_grid = d.max(dim=["number", "forecast_period", "forecast_reference_time"])
    iy, ix = np.unravel_index(np.nanargmax(peak_grid.values), peak_grid.shape)
    point = d.isel(latitude=iy, longitude=ix)
    print(f"river pixel {float(d.latitude[iy]):.3f}N {float(d.longitude[ix]):.3f}E, "
          f"{d.sizes['number']} members, peak forecast {float(point.max()):.0f} m3/s")
    print(f"5-year level {RL5:.0f} m3/s; watch level {RL5 * WATCH_FRACTION:.0f} m3/s")
    print(f"river crossed the 5-year level on {CROSSING.date()}\n")

    rows = []
    print(f"{'issued':<12}{'days before':<13}{'ACT':<30}{'WATCH':<30}")
    for rt in point.forecast_reference_time.values:
        issued = pd.Timestamp(rt)
        series = point.sel(forecast_reference_time=rt)
        row = {"issued": str(issued.date()),
               "days_before_crossing": int((CROSSING - issued).days)}
        cells = []
        for level, name in ((RL5, "act"), (RL5 * WATCH_FRACTION, "watch")):
            share = (series > level).mean(dim="number")
            fired = [fp for fp, f in zip(series.forecast_period.values, share.values)
                     if float(f) > MEMBER_SHARE]
            lead = pd.Timedelta(fired[0]).days if fired else None
            row[f"{name}_peak_member_share"] = round(float(share.max()), 3)
            row[f"{name}_lead_days"] = lead
            cells.append(f"{float(share.max()):.0%} peak, "
                         + (f"fires at {lead}d lead" if fired else "never fires"))
        print(f"{row['issued']:<12}{row['days_before_crossing']:<13}{cells[0]:<30}{cells[1]:<30}")
        rows.append(row)

    act = [r for r in rows if r["act_lead_days"] is not None]
    watch = [r for r in rows if r["watch_lead_days"] is not None]
    act_warn = max((r["days_before_crossing"] for r in act), default=0)
    watch_warn = max((r["days_before_crossing"] for r in watch), default=0)

    print(f"\nEarliest forecast that fires ACT:   {act_warn} days before the crossing")
    print(f"Earliest forecast that fires WATCH: {watch_warn} days before the crossing")
    print("\nGloFAS's own rule gives a couple of days. The watch level is what buys"
          "\nthe week and a bit, which is what it was added for.")

    os.makedirs(ART, exist_ok=True)
    out = os.path.join(ART, "replay_b1_forecast_lead.json")
    with open(out, "w") as fh:
        json.dump({"event": "Tana at Garissa, crossing 2018-04-20, peak 1883 m3/s",
                   "return_level_5yr_m3s": RL5,
                   "watch_fraction": WATCH_FRACTION,
                   "member_share_rule": MEMBER_SHARE,
                   "act_warning_days": act_warn,
                   "watch_warning_days": watch_warn,
                   "by_issue_date": rows,
                   "limits": ["one event only; 2019 and 2020 crossings untested",
                              "reforecast archive frozen since Nov 2024",
                              "reforecasts are not operational forecasts"]}, fh, indent=2)
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
