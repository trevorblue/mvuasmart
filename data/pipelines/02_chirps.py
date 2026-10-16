"""CHIRPS v2.0 ward-mean rainfall (CHC/UCSB, public, no auth).

Rewritten from the original export script, which opened a rasterio dataset per day and
never closed it. Over thousands of days that exhausted memory and silently produced
MISSING days, so the rain history came out with holes.

This version rasterises the ward polygons **once** per grid into a label array, then
reduces each day's array by index. One pass per day, no per-day datasets, no leak, and
much faster: 31 wards no longer need 31 mask operations a day.

Usage: 02_chirps.py <outdir> <kind> <start> <end>
  kind: daily (Africa final, falling back to global prelim) | monthly (Africa)
"""
from __future__ import annotations

import datetime as dt
import gzip
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio.features import rasterize
from rasterio.transform import from_origin

BASE = "https://data.chc.ucsb.edu/products/CHIRPS-2.0/"
# The global prelim GeoTIFFs ship without a geotransform; this is CHIRPS p05 global.
PRELIM_TRANSFORM = from_origin(-180, 50, 0.05, 0.05)
WORKERS = 4            # keep memory low: each worker holds one Africa-wide array

_label_cache: dict[tuple, tuple[np.ndarray, list]] = {}


def urls_for(day: dt.date, kind: str) -> list[tuple[str, str, str]]:
    if kind == "monthly":
        return [(f"{day:%Y-%m}", "final",
                 BASE + f"africa_monthly/tifs/chirps-v2.0.{day:%Y.%m}.tif.gz")]
    return [
        (f"{day:%Y-%m-%d}", "final",
         BASE + f"africa_daily/tifs/p05/{day:%Y}/chirps-v2.0.{day:%Y.%m.%d}.tif.gz"),
        (f"{day:%Y-%m-%d}", "prelim",
         BASE + f"prelim/global_daily/tifs/p05/{day:%Y}/chirps-v2.0.{day:%Y.%m.%d}.tif.gz"),
    ]


def ward_labels(wards: gpd.GeoDataFrame, transform, shape) -> tuple[np.ndarray, list]:
    """Burn ward polygons into an integer label array once per raster grid."""
    key = (tuple(np.round(transform[:6], 8)), shape)
    if key not in _label_cache:
        shapes = [(geom, i + 1) for i, geom in enumerate(wards.geometry)]
        labels = rasterize(
            shapes, out_shape=shape, transform=transform, fill=0,
            all_touched=True, dtype="int32",
        )
        _label_cache[key] = (labels, list(wards.ward_id))
    return _label_cache[key]


def ward_means(arr: np.ndarray, labels: np.ndarray, ward_ids: list) -> list:
    """Mean of valid pixels per ward, in one pass over the array."""
    valid = arr >= 0
    out = []
    for i, wid in enumerate(ward_ids, start=1):
        sel = (labels == i) & valid
        out.append((wid, round(float(arr[sel].mean()), 2) if sel.any() else None))
    return out


def fetch_day(day: dt.date, kind: str, wards: gpd.GeoDataFrame) -> list:
    # Retries back off. Without a pause the three attempts fire within milliseconds of
    # each other, so a server that is briefly refusing connections refuses all three and
    # the day is dropped. That is how a long run came back with 93 of 120 months and 151
    # of 197 days missing while every URL was individually fine: the failures were
    # throttling, not absent data, and the pipeline silently recorded them as MISSING.
    for key, status, url in urls_for(day, kind):
        for attempt in range(5):
            try:
                if attempt:
                    time.sleep(min(2 ** attempt, 30))
                r = requests.get(url, timeout=180)
                if r.status_code == 404:
                    break                       # try the next source
                r.raise_for_status()
                with rasterio.MemoryFile(gzip.decompress(r.content)) as mf, mf.open() as src:
                    arr = src.read(1).astype("float32")
                    transform = src.transform
                    if transform.is_identity:
                        transform = PRELIM_TRANSFORM
                    labels, ward_ids = ward_labels(wards, transform, arr.shape)
                    rows = ward_means(arr, labels, ward_ids)
                del arr
                return [(wid, key, val, status) for wid, val in rows]
            except requests.RequestException:
                continue
    print(f"MISSING {day}", flush=True)
    return []


def main(out: str, kind: str, start: str, end: str) -> None:
    wards = gpd.read_file(os.path.join(out, "wards.geojson"))
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    days = (
        pd.date_range(s, e, freq="MS").date if kind == "monthly" else pd.date_range(s, e).date
    )

    # Warm the label cache on one day first, so workers share it instead of each
    # rasterising the polygons themselves.
    first = fetch_day(days[0], kind, wards)
    with ThreadPoolExecutor(WORKERS) as pool:
        rest = list(pool.map(lambda d: fetch_day(d, kind, wards), days[1:]))

    res = first + [r for chunk in rest for r in chunk]
    col = "month" if kind == "monthly" else "feature_date"
    df = (
        pd.DataFrame(res, columns=["ward_id", col, "rain_mm", "chirps_status"])
        .sort_values(["ward_id", col])
    )
    path = os.path.join(out, f"raw_chirps_{kind}_{s}_{e}.csv")
    df.to_csv(path, index=False)
    missing = len(days) - df[col].nunique()
    print(f"{path}  {len(df)} rows, {df[col].nunique()} dates, {missing} missing")


if __name__ == "__main__":
    main(*sys.argv[1:5])
