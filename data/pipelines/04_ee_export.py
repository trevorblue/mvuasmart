"""Earth Engine ward-level exports for Ngao (see NGAO_DATA_PIPELINE.md).

Datasets: gfs (forecast archive), ecmwf (forecast archive), ndvi (+anomaly, VCI), static.
Every row carries feature_date and available_date so replays cannot read the future.

Usage:
  python 04_ee_export.py smoke  --county uasin_gishu
  python 04_ee_export.py gfs    --county uasin_gishu --seasons 2017-2025
  python 04_ee_export.py ndvi   --county garissa --start 2000-02-18 --end 2008-01-01 \
                                --baseline 2000-02-18 2006-01-01
  python 04_ee_export.py status
"""
import argparse
import json
import os
import sys

import ee

PROJECT = os.environ.get("EE_PROJECT", "climate-data-kenya")
DRIVE_FOLDER = "ngao_ee_exports"
RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")

GFS = "NOAA/GFS0P25"
GFS_BAND = "total_precipitation_surface"      # kg/m2 == mm, 1-6 h buckets
ECMWF = "ECMWF/NRT_FORECAST/IFS/OPER"
ECMWF_BAND = "total_precipitation_sfc"        # m, cumulative since hour 0
MOD13Q1 = "MODIS/061/MOD13Q1"

# Terra stopped collecting science data on 1 December 2026, so MOD13Q1 is now a closed
# archive: its last composite starts 2026-11-17 and is published about 2026-12-10. Every
# vegetation alert (B3, B4, B4_OBS) reads it, so without a replacement they go stale and
# ABSTAIN from about 11 January 2027 - see docs/SENSOR_TRANSITION.md.
#
# Two successors, and they are not interchangeable:
#   MYD13Q1  Aqua, same instrument family, same 250 m, same algorithm, afternoon overpass
#            instead of morning. The low-risk bridge, but Aqua is also near end of life.
#   VNP13A1  VIIRS, 500 m, the long-term continuity product. NASA states VIIRS products
#            are "similar, not identical" to MODIS, so it needs its own baseline.
#
# Whichever is used, the VCI baseline MUST be rebuilt from that sensor's own history.
# Comparing an Aqua or VIIRS reading against a Terra baseline puts a sensor difference
# into the anomaly, which is the same class of error as the greening trend that once made
# the drought index rank wards by how built-up they were.
MYD13Q1 = "MODIS/061/MYD13Q1"
VNP13A1 = "NASA/VIIRS/002/VNP13A1"
NDVI_SENSORS = {"terra": MOD13Q1, "aqua": MYD13Q1, "viirs": VNP13A1}

# available_ts = run time + lag. Confirmed against the catalog; re-check with `latency`.
GFS_LAG_HOURS = 6
ECMWF_LAG_HOURS = 12
NDVI_LAG_DAYS = 23                            # 16-day composite + 7 days processing

SCALES = {"gfs": 2000, "ecmwf": 2000, "ndvi": 250, "static": 100}


def wards(county: str) -> ee.FeatureCollection:
    """Ward polygons as an EE FeatureCollection, built from the local GeoJSON."""
    path = os.path.join(RAW, county, "wards.geojson")
    with open(path) as fh:
        gj = json.load(fh)
    feats = [
        ee.Feature(
            ee.Geometry(f["geometry"], None, False),
            {
                "ward_id": f["properties"]["ward_id"],
                "ward_name": f["properties"]["ward_name"],
                "county": f["properties"]["county"],
            },
        )
        for f in gj["features"]
    ]
    return ee.FeatureCollection(feats)


# --------------------------------------------------------------------------- GFS
def gfs_daily(start: str, end: str) -> ee.ImageCollection:
    """One image per issue day D with bands gfs_d1_mm..gfs_d7_mm and gfs_d1_n..gfs_d7_n.

    GFS precipitation is a 1-6 h bucket, not a running total, so a day total must sum
    only forecast hours that are multiples of 6 (see spec 6.2). Uses the 00 UTC run.
    """
    hours = [24 * (k - 1) + h for k in range(1, 8) for h in (6, 12, 18, 24)]
    col = (
        ee.ImageCollection(GFS)
        .filterDate(ee.Date(start).advance(-1, "day"), ee.Date(end).advance(8, "day"))
        .filter(ee.Filter.inList("forecast_hours", hours))
        .select(GFS_BAND)
    )
    n_days = ee.Date(end).difference(ee.Date(start), "day").round()

    def one_day(i):
        d = ee.Date(start).advance(ee.Number(i), "day")
        run = col.filter(
            ee.Filter.And(
                ee.Filter.gte("creation_time", d.millis()),
                ee.Filter.lt("creation_time", d.advance(1, "hour").millis()),
            )
        )
        bands = []
        for k in range(1, 8):
            hrs = [24 * (k - 1) + h for h in (6, 12, 18, 24)]
            sub = run.filter(ee.Filter.inList("forecast_hours", hrs))
            n = sub.size()
            # Only emit a day total when all 4 buckets exist; never a partial sum.
            tot = ee.Image(
                ee.Algorithms.If(
                    n.eq(4),
                    sub.sum(),
                    ee.Image.constant(0).updateMask(ee.Image.constant(0)),
                )
            ).rename(f"gfs_d{k}_mm")
            bands.append(tot.float())
            bands.append(ee.Image.constant(n).rename(f"gfs_d{k}_n").float())

            # Heaviest single 6-hour bucket in the day, for B2 flash flood.
            #
            # A day total cannot see a flash flood. 60 mm spread evenly over 24 hours
            # soaks in; 60 mm in one 6-hour burst runs off and fills a seasonal river
            # channel. The blueprint asks B2 for "flash flood within 2 days" and a daily
            # sum is physically unable to distinguish the two cases, which is why B2 was
            # the one alert whose own specification it could not meet.
            #
            # The buckets are already being fetched to build the day total, so this
            # costs one extra reducer and no extra download.
            peak = ee.Image(
                ee.Algorithms.If(
                    n.eq(4),
                    sub.max(),
                    ee.Image.constant(0).updateMask(ee.Image.constant(0)),
                )
            ).rename(f"gfs_d{k}_max6h_mm")
            bands.append(peak.float())
        avail = d.advance(GFS_LAG_HOURS, "hour")
        return (
            ee.Image.cat(bands)
            .set("feature_date", d.format("YYYY-MM-dd"))
            .set("available_date", avail.advance(3, "hour").format("YYYY-MM-dd"))  # EAT
            .set("available_ts", avail.format("YYYY-MM-dd'T'HH:mm:ss'Z'"))
        )

    return ee.ImageCollection(ee.List.sequence(0, n_days.subtract(1)).map(one_day))


# ------------------------------------------------------------------------- ECMWF
def ecmwf_daily(start: str, end: str) -> ee.ImageCollection:
    """One image per issue day D from the 12 UTC run of D-1.

    ECMWF precipitation is cumulative since hour 0 and in metres, so a day total is a
    difference of two steps, times 1000 (see spec 6.3).
    """
    offset = 12
    hours = [offset + 24 * k for k in range(0, 8)]
    col = (
        ee.ImageCollection(ECMWF)
        .filterDate(ee.Date(start).advance(-2, "day"), ee.Date(end).advance(9, "day"))
        .filter(ee.Filter.eq("model", "ifs"))
        .filter(ee.Filter.inList("forecast_hours", hours))
        .select(ECMWF_BAND)
    )
    n_days = ee.Date(end).difference(ee.Date(start), "day").round()

    def one_day(i):
        d = ee.Date(start).advance(ee.Number(i), "day")
        run_t = d.advance(-1, "day").advance(offset, "hour")
        run = col.filter(
            ee.Filter.And(
                ee.Filter.gte("creation_time", run_t.millis()),
                ee.Filter.lt("creation_time", run_t.advance(1, "hour").millis()),
            )
        )
        bands = []
        for k in range(1, 8):
            lo = run.filter(ee.Filter.eq("forecast_hours", offset + 24 * (k - 1)))
            hi = run.filter(ee.Filter.eq("forecast_hours", offset + 24 * k))
            ok = lo.size().eq(1).And(hi.size().eq(1))
            diff = ee.Image(
                ee.Algorithms.If(
                    ok,
                    ee.Image(hi.first()).subtract(ee.Image(lo.first())).max(0).multiply(1000),
                    ee.Image.constant(0).updateMask(ee.Image.constant(0)),
                )
            ).rename(f"ecmwf_d{k}_mm")
            bands.append(diff.float())
        avail = run_t.advance(ECMWF_LAG_HOURS, "hour")
        return (
            ee.Image.cat(bands)
            .set("feature_date", d.format("YYYY-MM-dd"))
            .set("available_date", avail.advance(3, "hour").format("YYYY-MM-dd"))
            .set("available_ts", avail.format("YYYY-MM-dd'T'HH:mm:ss'Z'"))
        )

    return ee.ImageCollection(ee.List.sequence(0, n_days.subtract(1)).map(one_day))


# -------------------------------------------------------------------------- NDVI
def flood_extent(wet_start: str, wet_end: str, dry_start: str, dry_end: str) -> ee.Image:
    """Share of each ward newly under water, from MODIS surface reflectance.

    Radar flood maps only begin in 2014 and no prepared product covers the Oct-Dec 2006
    Horn of Africa floods, so this computes the flooding directly: MODIS reflectance runs
    from 2000, and water is dark in shortwave infrared and bright in green. Taking the
    water index at its dry-season peak and at its flood-season peak, anything wet in the
    second but not the first is new standing water.

    This is the "flooded area" amplifier the blueprint asks for, and it matters because
    Rift Valley fever comes from mosquito eggs that hatch when depressions actually
    flood, not merely when it rains.
    """
    col = "MODIS/061/MOD09A1"           # 8-day, 500 m, from 2000

    def mndwi(img):
        # Modified Normalised Difference Water Index: green (b04) vs shortwave (b06)
        return img.normalizedDifference(["sur_refl_b04", "sur_refl_b06"]).rename("mndwi")

    wet = ee.ImageCollection(col).filterDate(wet_start, wet_end).map(mndwi).max()
    dry = ee.ImageCollection(col).filterDate(dry_start, dry_end).map(mndwi).max()
    return wet.gt(0).And(dry.lte(0)).rename("flooded_frac").float()


# ESA WorldCover v200 classes that carry the food and grazing signal we monitor:
# 20 shrubland, 30 grassland, 40 cropland. Everything else is excluded on purpose.
# Built-up (50), bare (60), water (80) and tree cover (10) are all removed: towns and
# bare ground have permanently low greenness, so including them makes a ward look
# droughted every year, and closed forest stays green through a drought, which hides one.
VEG_MASK_CLASSES = [20, 30, 40]


def vegetation_mask() -> ee.Image:
    """1 over shrubland, grassland and cropland; masked out everywhere else."""
    lc = ee.Image("ESA/WorldCover/v200/2021").select("Map")
    keep = lc.eq(VEG_MASK_CLASSES[0])
    for cls in VEG_MASK_CLASSES[1:]:
        keep = keep.Or(lc.eq(cls))
    return keep.selfMask().rename("veg")


def ndvi_raw(start: str, end: str, mask_veg: bool = True,
             sensor: str = "terra") -> ee.ImageCollection:
    """Ward-mean NDVI per 16-day composite over grazing and cropping land only.

    The anomaly and VCI baseline is computed later in pandas (features.py). Doing it
    there instead of in Earth Engine keeps the leakage rule — baselines must exclude the
    test years — in testable Python, and keeps each request light enough to download
    directly.

    `mask_veg` restricts the ward average to VEG_MASK_CLASSES. Without it the average
    includes Eldoret town, and the drought index then tracks how built-up a ward is
    rather than how dry it is (measured: correlation -0.64 with built-up fraction, which
    put the two most urban wards in Uasin Gishu in "extreme drought" during the growing
    season).
    """
    veg = vegetation_mask()
    collection = NDVI_SENSORS[sensor]
    # VIIRS names its quality band differently; both encode 0 = good, 1 = marginal.
    qa_band = "pixel_reliability" if sensor == "viirs" else "SummaryQA"

    def clean(img):
        qa = img.select(qa_band)
        ndvi = img.select("NDVI").multiply(0.0001).updateMask(qa.lte(1)).rename("ndvi")
        if mask_veg:
            ndvi = ndvi.updateMask(veg)
        d = ee.Date(img.get("system:time_start"))
        return (
            ndvi.float()
            .set("feature_date", d.format("YYYY-MM-dd"))
            .set("available_date", d.advance(NDVI_LAG_DAYS, "day").format("YYYY-MM-dd"))
            .set("available_ts", d.advance(NDVI_LAG_DAYS, "day").format("YYYY-MM-dd'T'00:00:00'Z'"))
        )

    return ee.ImageCollection(collection).filterDate(start, end).map(clean)


def ndvi_composites(start: str, end: str, bl_start: str, bl_end: str) -> ee.ImageCollection:
    """MOD13Q1 NDVI with per-DOY anomaly and Kogan VCI from a leakage-safe baseline."""
    veg = vegetation_mask()

    def clean(img):
        qa = img.select("SummaryQA")
        return (
            img.select("NDVI").multiply(0.0001)
            .updateMask(qa.lte(1))                     # keep good + marginal
            .updateMask(veg)                           # cropping and grazing land only
            .rename("ndvi")
            .copyProperties(img, ["system:time_start"])
        )

    base = ee.ImageCollection(MOD13Q1).filterDate(bl_start, bl_end).map(clean)
    col = ee.ImageCollection(MOD13Q1).filterDate(start, end).map(clean)

    def one(img):
        img = ee.Image(img)
        d = ee.Date(img.get("system:time_start"))
        doy = d.getRelative("day", "year")
        same = base.filter(ee.Filter.calendarRange(doy, doy, "day_of_year"))
        mean = same.mean()
        lo = same.min()
        hi = same.max()
        ndvi = img.select("ndvi")
        anom = ndvi.subtract(mean).rename("ndvi_anom")
        vci = (
            ndvi.subtract(lo)
            .divide(hi.subtract(lo).max(0.01))
            .multiply(100)
            .clamp(0, 100)
            .rename("vci")
        )
        return (
            ee.Image.cat([ndvi, anom, vci]).float()
            .set("feature_date", d.format("YYYY-MM-dd"))
            .set("available_date", d.advance(NDVI_LAG_DAYS, "day").format("YYYY-MM-dd"))
            .set("available_ts", d.advance(NDVI_LAG_DAYS, "day").format("YYYY-MM-dd'T'00:00:00'Z'"))
        )

    return col.map(one)


# ------------------------------------------------------------------------ static
def static_image() -> ee.Image:
    """Terrain, water, land cover and population layers used by the flood rules."""
    hand = ee.Image("MERIT/Hydro/v1_0_1").select("hnd").rename("hand_m")
    occ = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").unmask(0)
    lc = ee.Image("ESA/WorldCover/v200/2021").select("Map")
    pop = ee.ImageCollection("WorldPop/GP/100m/pop").filter(
        ee.Filter.And(ee.Filter.eq("country", "KEN"), ee.Filter.eq("year", 2020))
    ).mosaic().rename("population_2020")
    return ee.Image.cat([
        hand,
        hand.lt(5).rename("frac_hand_lt5m"),
        occ.rename("water_occurrence_pct"),
        occ.gt(10).rename("frac_often_water"),
        lc.eq(40).rename("frac_cropland"),
        lc.eq(30).rename("frac_grassland"),
        lc.eq(20).rename("frac_shrubland"),
        lc.eq(10).rename("frac_trees"),
        lc.eq(50).rename("frac_built"),
        pop,
    ]).float()


# ------------------------------------------------------------------------ export
def to_rows(
    coll: ee.ImageCollection,
    fc: ee.FeatureCollection,
    scale: int,
    band: str | None = None,
) -> ee.FeatureCollection:
    """Reduce every image over every ward, carrying the date properties onto each row.

    `band` must be given for a single-band image: reduceRegions names a lone mean output
    "mean", not after the band, so the column would otherwise come back empty.
    """
    reducer = ee.Reducer.mean()
    if band:
        reducer = reducer.setOutputs([band])

    def per_image(img):
        img = ee.Image(img)
        props = {
            "feature_date": img.get("feature_date"),
            "available_date": img.get("available_date"),
            "available_ts": img.get("available_ts"),
        }
        return img.reduceRegions(
            collection=fc, reducer=reducer, scale=scale, tileScale=4
        ).map(lambda f: f.set(props))

    return coll.map(per_image).flatten()


def fetch(rows, name, selectors, county):
    """Download a result straight to data/raw_exports/<county>/, no Drive round trip."""
    import requests

    url = rows.getDownloadURL(filetype="CSV", selectors=selectors, filename=name)
    out = os.path.join(RAW, county, f"{name}.csv")
    with requests.get(url, timeout=1800, stream=True) as r:
        r.raise_for_status()
        with open(out, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    n = sum(1 for _ in open(out)) - 1
    print(f"  fetched {name}: {n} rows -> {out}")
    return out


def start_task(rows, name, selectors):
    task = ee.batch.Export.table.toDrive(
        collection=rows,
        description=name,
        folder=DRIVE_FOLDER,
        fileNamePrefix=name,
        fileFormat="CSV",
        selectors=selectors,
    )
    task.start()
    print(f"  started {name}  (task {task.id})")
    return task


COMMON = ["ward_id", "ward_name", "county", "feature_date", "available_date", "available_ts"]


def year_chunks(start: str, end: str, years: int = 1):
    """Split a date range into chunks so each request stays inside EE's compute limit."""
    import datetime as dt

    s = dt.date.fromisoformat(start)
    e = dt.date.fromisoformat(end)
    out = []
    while s < e:
        nxt = min(dt.date(s.year + years, s.month, s.day), e)
        out.append((s.isoformat(), nxt.isoformat()))
        s = nxt
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "command",
        choices=["smoke", "gfs", "ecmwf", "ndvi", "ndvi_raw", "static", "flood", "status"],
    )
    ap.add_argument("--county", default="uasin_gishu")
    ap.add_argument("--seasons", help="e.g. 2017-2025: exports Sep 1 -> Feb 1 per season")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--baseline", nargs=2, metavar=("START", "END"))
    ap.add_argument("--dry", nargs=2, metavar=("START", "END"),
                    help="dry-season reference window for the flood command")
    ap.add_argument("--no-veg-mask", action="store_true",
                    help="NDVI over every pixel including towns; only for comparison, not for alerts")
    ap.add_argument("--sensor", default="terra", choices=sorted(NDVI_SENSORS),
                    help="terra (closed 1 Dec 2026), aqua (bridge), viirs (long term). "
                         "A sensor needs its own VCI baseline: see docs/SENSOR_TRANSITION.md")
    ap.add_argument("--fetch", action="store_true",
                    help="download straight to data/raw_exports instead of queueing a Drive task")
    a = ap.parse_args()

    ee.Initialize(project=PROJECT)

    if a.command == "status":
        for t in ee.batch.Task.list()[:40]:
            s = t.status()
            print(f"{s['state']:10} {s.get('description','')[:55]:55} {s.get('error_message','')[:60]}")
        return

    fc = wards(a.county)

    if a.command == "smoke":
        two = fc.limit(2)
        g = gfs_daily("2021-10-05", "2021-10-06")
        print("GFS 2021-10-05:", to_rows(g, two, SCALES["gfs"]).getInfo()["features"][0]["properties"])
        e = ecmwf_daily("2026-10-10", "2026-10-11")
        print("ECMWF 2026-10-10:", to_rows(e, two, SCALES["ecmwf"]).getInfo()["features"][0]["properties"])
        return

    if a.command == "gfs":
        y0, y1 = (int(x) for x in a.seasons.split("-"))
        sel = (COMMON + [f"gfs_d{k}_mm" for k in range(1, 8)]
               + [f"gfs_d{k}_max6h_mm" for k in range(1, 8)]
               + [f"gfs_d{k}_n" for k in range(1, 8)])
        for y in range(y0, y1 + 1):
            s, e = f"{y}-09-01", f"{y + 1}-02-01"
            if y == 2017:
                s = "2017-09-01"                      # 7-day forecasts exist from 2017-07-10
            rows = to_rows(gfs_daily(s, e), fc, SCALES["gfs"])
            name = f"ngao_gfs_{a.county}_{y}_{y+1}_00z"
            fetch(rows, name, sel, a.county) if a.fetch else start_task(rows, name, sel)
        return

    if a.command == "ecmwf":
        sel = COMMON + [f"ecmwf_d{k}_mm" for k in range(1, 8)]
        # One year per request: a longer range exceeds the interactive compute limit.
        for y0, y1 in year_chunks(a.start, a.end):
            rows = to_rows(ecmwf_daily(y0, y1), fc, SCALES["ecmwf"])
            name = f"ngao_ecmwf_{a.county}_{y0}_{y1}_12zprev".replace("-", "")
            fetch(rows, name, sel, a.county) if a.fetch else start_task(rows, name, sel)
        return

    if a.command == "ndvi_raw":
        sel = COMMON + ["ndvi"]
        masked = not a.no_veg_mask
        stem = "ndvimasked" if masked else "ndviraw"
        # The sensor goes in the filename for anything but Terra, so a mixed-sensor
        # directory can never be loaded as one series by accident.
        if a.sensor != "terra":
            stem = f"{stem}{a.sensor}"
        for y0, y1 in year_chunks(a.start, a.end, years=4):
            rows = to_rows(ndvi_raw(y0, y1, mask_veg=masked, sensor=a.sensor),
                           fc, SCALES["ndvi"], band="ndvi")
            name = f"ngao_{stem}_{a.county}_{y0}_{y1}".replace("-", "")
            fetch(rows, name, sel, a.county) if a.fetch else start_task(rows, name, sel)
        return

    if a.command == "ndvi":
        bl0, bl1 = a.baseline
        sel = COMMON + ["ndvi", "ndvi_anom", "vci"]
        rows = to_rows(ndvi_composites(a.start, a.end, bl0, bl1), fc, SCALES["ndvi"])
        name = f"ngao_ndvi_{a.county}_{a.start}_{a.end}_bl{bl0[:4]}-{bl1[:4]}".replace("-", "")
        fetch(rows, name, sel, a.county) if a.fetch else start_task(rows, name, sel)
        return

    if a.command == "flood":
        # Default window: the Oct-Dec 2006 floods against that year's dry season.
        # --dry gives the same-year dry-season reference for any other flood event, so
        # several independent events can be measured the same way.
        start = a.start or "2006-11-01"
        end = a.end or "2006-12-31"
        dry0, dry1 = a.dry if a.dry else (f"{start[:4]}-07-01", f"{start[:4]}-09-15")
        img = flood_extent(start, end, dry0, dry1)
        rows = img.reduceRegions(
            collection=fc,
            reducer=ee.Reducer.mean().setOutputs(["flooded_frac"]),
            scale=500, tileScale=4,
        )
        sel = ["ward_id", "ward_name", "county", "flooded_frac"]
        name = f"ngao_flood_{a.county}_{(a.start or '20061101')}".replace("-", "")
        fetch(rows, name, sel, a.county) if a.fetch else start_task(rows, name, sel)
        return

    if a.command == "static":
        img = static_image()
        rows = img.reduceRegions(
            collection=fc, reducer=ee.Reducer.mean(), scale=SCALES["static"], tileScale=8
        )
        pop = img.select("population_2020").reduceRegions(
            collection=rows, reducer=ee.Reducer.sum().setOutputs(["population_2020_sum"]),
            scale=SCALES["static"], tileScale=8,
        )
        sel = ["ward_id", "ward_name", "county", "hand_m", "frac_hand_lt5m",
               "water_occurrence_pct", "frac_often_water", "frac_cropland", "frac_grassland",
               "frac_shrubland", "frac_trees", "frac_built", "population_2020_sum"]
        name = f"ngao_static_{a.county}"
        fetch(pop, name, sel, a.county) if a.fetch else start_task(pop, name, sel)
        return


if __name__ == "__main__":
    sys.exit(main())
