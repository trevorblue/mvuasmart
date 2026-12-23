"""Bring every input the scorers read up to the scoring date, so a daily run scores today.

Why this exists
---------------
Until 22 December 2026 the daily job had no working refresh step. `run_daily.py` called
`04_ee_export.py --county X --as-of Y`, but that script takes a subcommand and has no
`--as-of` option, so the call failed every time and every run re-scored whatever was
already on disk. The newest GFS row on disk was 31 January 2026, and every A1/A2 score
after that was a January forecast carrying a later date.

What it fetches
---------------
Each source writes its own `*_live*` file beside the archive. The archive is never
rewritten, and the loaders de-duplicate on (ward_id, feature_date), keeping the live row.

  gfs     Earth Engine NOAA/GFS0P25, 00Z runs, last 40 issue days. Same reducer as the
          training archive (04_ee_export.gfs_daily), so the live numbers are the same
          kind of number the models were fitted on.   -> ngao_gfs_<county>_live_00z.csv
  ndvi    Earth Engine MODIS MOD13Q1, vegetation-masked, last 200 days.
                                                       -> ngao_ndvimasked_<county>_live.csv
  chirps  Earth Engine CHIRPS daily (final), last 75 days. Final CHIRPS lands about three
          weeks late; the scorers know that and say which date the rain term is as of.
                                                       -> raw_chirps_daily_live.csv
  era5    Open-Meteo ERA5-Land archive at ward centroids, last 75 days. No key. About
          five days behind real time, which features.py already accounts for.
                                                       -> era5_land_daily_live.csv
  glofas  Open-Meteo GloFAS v4, 30-day, 50-member ensemble, river counties only. No key.
                                                       -> glofas_ensemble_forecast_30d_live.csv

Every source may fail on its own. A failed source leaves the scorers looking at old data,
and they ABSTAIN and say why rather than scoring it as if it were today's.

Credentials
-----------
Earth Engine: locally, the `earthengine authenticate` login is used. On a runner, set
GEE_SA_KEY_FILE (or GOOGLE_APPLICATION_CREDENTIALS) to a service-account JSON file.

Usage
-----
  python data/pipelines/10_live_refresh.py --as-of 2026-12-22
  python data/pipelines/10_live_refresh.py --sources era5,glofas      (no Earth Engine)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from datetime import date, timedelta

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "raw_exports")

# Which counties each source is fetched for, and why.
GFS_COUNTIES = ["uasin_gishu"]          # A1, A2, A3, A4, B2 are scored here only
NDVI_COUNTIES = ["uasin_gishu", "garissa", "wajir", "mandera", "tana_river", "kilifi"]
CHIRPS_COUNTIES = NDVI_COUNTIES          # C1's rain term
# All six, including Mandera and Kilifi, which had NO ERA5 history at all.
#
# FIXED 22 Dec 2026. Those two were left out because the original Earth Engine export was
# rate-limited and never retried, so B3 Rift Valley fever produced nothing for either county
# - 65 of the 110 abstained B3 rows. Leaving them out of the refresh list guaranteed they
# would stay empty for ever, because a retry of a list they are not on cannot fetch them.
# Open-Meteo serves their history as readily as anyone else's; nothing about those counties
# was ever the problem.
ERA5_COUNTIES = ["uasin_gishu", "garissa", "wajir", "tana_river", "mandera", "kilifi"]
RIVER_COUNTIES = ["garissa"]             # B1: the Tana at Garissa has a known return level

SOURCES = ["gfs", "ndvi", "chirps", "era5", "glofas"]


def _ee_module():
    """Import 04_ee_export.py, whose name starts with a digit, without copying its code."""
    spec = importlib.util.spec_from_file_location(
        "ee_export", os.path.join(HERE, "04_ee_export.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ee_init(E) -> None:
    import ee
    key = os.environ.get("GEE_SA_KEY_FILE") or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if key and os.path.exists(key):
        with open(key, encoding="utf-8") as fh:
            email = json.load(fh)["client_email"]
        ee.Initialize(ee.ServiceAccountCredentials(email, key), project=E.PROJECT)
        print(f"  Earth Engine: service account {email.split('@')[0]}@...")
    else:
        ee.Initialize(project=E.PROJECT)
        print("  Earth Engine: local login")


# ------------------------------------------------------------------ Earth Engine
def refresh_gfs(E, county: str, as_of: date) -> str:
    start = (as_of - timedelta(days=40)).isoformat()
    end = (as_of + timedelta(days=1)).isoformat()        # gfs_daily's end is exclusive
    sel = (E.COMMON + [f"gfs_d{k}_mm" for k in range(1, 8)]
           + [f"gfs_d{k}_max6h_mm" for k in range(1, 8)]
           + [f"gfs_d{k}_n" for k in range(1, 8)])
    rows = E.to_rows(E.gfs_daily(start, end), E.wards(county), E.SCALES["gfs"])
    return E.fetch(rows, f"ngao_gfs_{county}_live_00z", sel, county)


def refresh_ndvi(E, county: str, as_of: date) -> str:
    start = (as_of - timedelta(days=200)).isoformat()
    end = (as_of + timedelta(days=1)).isoformat()
    rows = E.to_rows(E.ndvi_raw(start, end, mask_veg=True), E.wards(county),
                     E.SCALES["ndvi"], band="ndvi")
    path = E.fetch(rows, f"ngao_ndvimasked_{county}_live", E.COMMON + ["ndvi"], county)
    # A composite is only "published" once its available_date has passed. Earth Engine
    # can list a composite before then; keep the stamp it carries, and drop nothing, so
    # the loaders' available_date filter decides.
    return path


def refresh_chirps(E, county: str, as_of: date) -> str:
    import ee
    start = (as_of - timedelta(days=75)).isoformat()
    end = (as_of + timedelta(days=1)).isoformat()

    def stamp(img):
        d = img.date()
        # Final CHIRPS is published about three weeks after the day it describes.
        return (img.select("precipitation").rename("rain_mm")
                .set("feature_date", d.format("YYYY-MM-dd"))
                .set("available_date", d.advance(21, "day").format("YYYY-MM-dd"))
                .set("available_ts", d.advance(21, "day").format("YYYY-MM-dd'T'HH:mm:ss'Z'")))

    col = ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY").filterDate(start, end).map(stamp)
    rows = E.to_rows(col, E.wards(county), 5566, band="rain_mm")
    name = "raw_chirps_daily_live"
    path = E.fetch(rows, name, ["ward_id", "feature_date", "rain_mm"], county)
    df = pd.read_csv(path)
    df["chirps_status"] = "final"
    df.to_csv(path, index=False)
    return path


# -------------------------------------------------------------------- Open-Meteo
def _openmeteo(url: str, params: dict, wards: pd.DataFrame, chunk: int = 10) -> pd.DataFrame:
    frames = []
    for i in range(0, len(wards), chunk):
        sub = wards.iloc[i:i + chunk]
        p = dict(params,
                 latitude=",".join(map(str, sub.centroid_lat)),
                 longitude=",".join(map(str, sub.centroid_lon)))
        for attempt in range(5):
            r = requests.get(url, params=p, timeout=180)
            if r.status_code == 429:            # free tier rate limit: wait it out
                time.sleep(65)
                continue
            r.raise_for_status()
            break
        js = r.json()
        js = js if isinstance(js, list) else [js]
        for wid, j in zip(sub.ward_id, js):
            d = pd.DataFrame(j["daily"])
            d.insert(0, "ward_id", wid)
            frames.append(d)
        time.sleep(1.5)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _wards(county: str) -> pd.DataFrame:
    return pd.read_csv(os.path.join(RAW, county, "wards.csv"))


def refresh_era5(county: str, as_of: date) -> str:
    w = _wards(county)
    s, e = (as_of - timedelta(days=75)).isoformat(), as_of.isoformat()
    land = _openmeteo("https://archive-api.open-meteo.com/v1/archive", dict(
        start_date=s, end_date=e, models="era5_land", timezone="Africa/Nairobi",
        daily="soil_moisture_0_to_7cm_mean,soil_moisture_28_to_100cm_mean,"
              "temperature_2m_mean,temperature_2m_max,relative_humidity_2m_mean"), w)
    rain = _openmeteo("https://archive-api.open-meteo.com/v1/archive", dict(
        start_date=s, end_date=e, models="era5", timezone="Africa/Nairobi",
        daily="precipitation_sum"), w)
    m = land.merge(rain, on=["ward_id", "time"], how="left").rename(columns={
        "time": "feature_date",
        "soil_moisture_0_to_7cm_mean": "soil_moist_top",
        "soil_moisture_28_to_100cm_mean": "soil_moist_root",
        "temperature_2m_mean": "t2m_mean_c", "temperature_2m_max": "t2m_max_c",
        "relative_humidity_2m_mean": "rh_mean_pct", "precipitation_sum": "era5_rain_mm"})
    # The archive answers with nulls for the days it has not processed yet. Those are
    # not observations, so they are not written: a null row would look like a measured
    # day with missing values.
    vals = ["soil_moist_top", "t2m_mean_c", "rh_mean_pct", "era5_rain_mm"]
    m = m.dropna(subset=vals, how="all")
    path = os.path.join(RAW, county, "era5_land_daily_live.csv")
    m.to_csv(path, index=False)
    print(f"  era5 {county}: {len(m)} rows, newest {m.feature_date.max() if len(m) else '-'}")
    return path


def refresh_glofas(county: str, as_of: date) -> str:
    w = _wards(county)
    ens = _openmeteo("https://flood-api.open-meteo.com/v1/flood",
                     dict(forecast_days=30, ensemble="true", daily="river_discharge"),
                     w, chunk=30)
    # The issue date is the day the ensemble was fetched; B1 abstains once it is old.
    ens["issue_date"] = as_of.isoformat()
    path = os.path.join(RAW, county, "glofas_ensemble_forecast_30d_live.csv")
    ens.to_csv(path, index=False)
    print(f"  glofas {county}: {len(ens)} rows, {ens.time.min()} to {ens.time.max()}")
    return path


def backfill(E, county: str, start: date, end: date) -> None:
    """Fill a historical gap with the same reducers the live refresh uses, a year at a time.

    Written for two gaps found on 22 Dec 2026:
      * CHIRPS for eight Uasin Gishu wards was blank on every day, because the local
        rasteriser in 02_chirps.py found no pixel centre inside those polygons. Earth
        Engine's area-weighted reduceRegions does not have that failure.
      * GFS between the archive (ends 31 Jan 2026) and the live window, which holds the
        2026 short-rains season: the only season no model has yet seen.
    Files are named so the loaders' sort puts them after the old archive and before
    the live file, so they win de-duplication over the archive and lose it to live.
    """
    import ee
    y = start
    while y < end:
        nxt = min(date(y.year + 1, 1, 1), end)

        def stamp(img):
            d = img.date()
            return (img.select("precipitation").rename("rain_mm")
                    .set("feature_date", d.format("YYYY-MM-dd"))
                    .set("available_date", d.advance(21, "day").format("YYYY-MM-dd"))
                    .set("available_ts", d.advance(21, "day").format("YYYY-MM-dd'T'HH:mm:ss'Z'")))

        col = (ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY")
               .filterDate(y.isoformat(), nxt.isoformat()).map(stamp))
        rows = E.to_rows(col, E.wards(county), 5566, band="rain_mm")
        path = E.fetch(rows, f"raw_chirps_daily_ee_{y.year}", ["ward_id", "feature_date", "rain_mm"],
                       county)
        df = pd.read_csv(path)
        df["chirps_status"] = "final"
        df.to_csv(path, index=False)
        y = nxt


def backfill_gfs(E, county: str, start: date, end: date) -> str:
    sel = (E.COMMON + [f"gfs_d{k}_mm" for k in range(1, 8)]
           + [f"gfs_d{k}_max6h_mm" for k in range(1, 8)]
           + [f"gfs_d{k}_n" for k in range(1, 8)])
    rows = E.to_rows(E.gfs_daily(start.isoformat(), end.isoformat()), E.wards(county),
                     E.SCALES["gfs"])
    return E.fetch(rows, f"ngao_gfs_{county}_{start:%Y%m%d}_{end:%Y%m%d}_00z", sel, county)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=date.today().isoformat())
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--backfill-chirps", nargs=3, metavar=("COUNTY", "START", "END"))
    ap.add_argument("--backfill-gfs", nargs=3, metavar=("COUNTY", "START", "END"))
    a = ap.parse_args()
    if a.backfill_chirps or a.backfill_gfs:
        E = _ee_module()
        _ee_init(E)
        if a.backfill_chirps:
            c, s, e = a.backfill_chirps
            backfill(E, c, date.fromisoformat(s), date.fromisoformat(e))
        if a.backfill_gfs:
            c, s, e = a.backfill_gfs
            backfill_gfs(E, c, date.fromisoformat(s), date.fromisoformat(e))
        return 0
    as_of = date.fromisoformat(a.as_of)
    wanted = [s.strip() for s in a.sources.split(",") if s.strip()]

    failed: list[str] = []
    done: list[str] = []

    def attempt(label, fn, *args):
        try:
            fn(*args)
            done.append(label)
        except Exception as exc:                 # one source failing must not stop the rest
            failed.append(label)
            print(f"  FAILED {label}: {type(exc).__name__}: {str(exc)[:200]}")

    if any(s in wanted for s in ("gfs", "ndvi", "chirps")):
        try:
            E = _ee_module()
            _ee_init(E)
        except Exception as exc:
            print(f"  Earth Engine unavailable: {type(exc).__name__}: {str(exc)[:200]}")
            failed += [s for s in ("gfs", "ndvi", "chirps") if s in wanted]
            wanted = [s for s in wanted if s not in ("gfs", "ndvi", "chirps")]
            E = None
        if E is not None:
            if "gfs" in wanted:
                for c in GFS_COUNTIES:
                    attempt(f"gfs:{c}", refresh_gfs, E, c, as_of)
            if "ndvi" in wanted:
                for c in NDVI_COUNTIES:
                    attempt(f"ndvi:{c}", refresh_ndvi, E, c, as_of)
            if "chirps" in wanted:
                for c in CHIRPS_COUNTIES:
                    attempt(f"chirps:{c}", refresh_chirps, E, c, as_of)

    if "era5" in wanted:
        for c in ERA5_COUNTIES:
            attempt(f"era5:{c}", refresh_era5, c, as_of)
    if "glofas" in wanted:
        for c in RIVER_COUNTIES:
            attempt(f"glofas:{c}", refresh_glofas, c, as_of)

    print(f"\nrefreshed {len(done)}: {', '.join(done) or '-'}")
    print(f"failed    {len(failed)}: {', '.join(failed) or '-'}")
    # Partial success is still success: the scorers abstain wherever a source is stale.
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
