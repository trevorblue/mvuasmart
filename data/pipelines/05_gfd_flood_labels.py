"""Download mapped Global Flood Database events summarized by project ward.

Usage:
  python data/pipelines/05_gfd_flood_labels.py
  python data/pipelines/05_gfd_flood_labels.py --counties garissa tana_river
"""
import argparse
import json
import os
from pathlib import Path

import ee
import requests

PROJECT = os.environ.get("EE_PROJECT", "climate-data-kenya")
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw_exports"
OUTPUT = RAW / "flood_labels"
GFD = "GLOBAL_FLOOD_DB/MODIS_EVENTS/V1"
DEFAULT_COUNTIES = ["uasin_gishu", "garissa", "tana_river", "wajir", "mandera", "kilifi"]
SCALE_METERS = 250


def wards(counties: list[str]) -> ee.FeatureCollection:
    features = []
    for county in counties:
        path = RAW / county / "wards.geojson"
        with path.open(encoding="utf-8") as fh:
            geojson = json.load(fh)
        for feature in geojson["features"]:
            properties = feature["properties"]
            features.append(
                ee.Feature(
                    ee.Geometry(feature["geometry"], None, False),
                    {
                        "ward_id": properties["ward_id"],
                        "ward_name": properties["ward_name"],
                        "county": county,
                    },
                )
            )
    return ee.FeatureCollection(features)


def event_catalog(events: ee.ImageCollection) -> ee.FeatureCollection:
    properties = [
        "id",
        "dfo_country",
        "dfo_main_cause",
        "dfo_severity",
        "dfo_validation_type",
        "dfo_centroid_x",
        "dfo_centroid_y",
        "glide_index",
        "countries",
        "cc",
    ]

    def as_feature(image):
        image = ee.Image(image)
        event_dates = ee.Dictionary(
            {
                "event_period": image.get("system:index"),
                "event_start_ms": image.get("system:time_start"),
                "event_end_ms": image.get("system:time_end"),
            }
        )
        return ee.Feature(
            None,
            image.toDictionary(properties).combine(event_dates, True),
        )

    return ee.FeatureCollection(events.map(as_feature))


def ward_event_rows(events: ee.ImageCollection, ward_shapes: ee.FeatureCollection):
    def summarize(image):
        image = ee.Image(image)
        flooded_share = (
            image.select("flooded")
            .eq(1)
            .updateMask(image.select("jrc_perm_water").eq(0))
            .rename("flooded_share")
        )
        quality = image.select(["clear_perc", "clear_views"])
        summaries = flooded_share.addBands(quality).reduceRegions(
            collection=ward_shapes,
            reducer=ee.Reducer.mean(),
            scale=SCALE_METERS,
            tileScale=4,
        )
        event_properties = {
            "event_id": image.get("id"),
            "event_period": image.get("system:index"),
            "event_start_ms": image.get("system:time_start"),
            "event_end_ms": image.get("system:time_end"),
        }
        return summaries.map(lambda feature: feature.set(event_properties))

    return ee.FeatureCollection(events.map(summarize).flatten())


def download(rows: ee.FeatureCollection, filename: str, selectors: list[str]) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    destination = OUTPUT / filename
    temporary = destination.with_suffix(destination.suffix + ".partial")
    url = rows.getDownloadURL(filetype="CSV", selectors=selectors, filename=filename)
    complete = False
    try:
        with requests.get(url, timeout=1800, stream=True) as response:
            response.raise_for_status()
            with temporary.open("wb") as output:
                for chunk in response.iter_content(1 << 20):
                    if chunk:
                        output.write(chunk)
        os.replace(temporary, destination)
        complete = True
    finally:
        if not complete and temporary.exists():
            temporary.unlink()
    with destination.open(encoding="utf-8") as output:
        row_count = sum(1 for _ in output) - 1
    print(f"Downloaded {row_count} rows -> {destination}")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counties", nargs="+", default=DEFAULT_COUNTIES)
    args = parser.parse_args()

    ee.Initialize(project=PROJECT)
    ward_shapes = wards(args.counties)
    events = (
        ee.ImageCollection(GFD)
        .filterBounds(ward_shapes.geometry())
        .filter(ee.Filter.stringContains("cc", "KEN"))
    )
    print(
        "Mapped events listing Kenya in the catalog country codes and intersecting "
        f"selected wards: {events.size().getInfo()}"
    )

    download(
        event_catalog(events),
        "gfd_kenya_event_catalog.csv",
        [
            "id",
            "event_period",
            "event_start_ms",
            "event_end_ms",
            "dfo_country",
            "dfo_main_cause",
            "dfo_severity",
            "dfo_validation_type",
            "dfo_centroid_x",
            "dfo_centroid_y",
            "glide_index",
            "countries",
            "cc",
        ],
    )
    download(
        ward_event_rows(events, ward_shapes),
        "gfd_kenya_ward_event_labels.csv",
        [
            "ward_id",
            "ward_name",
            "county",
            "event_id",
            "event_period",
            "event_start_ms",
            "event_end_ms",
            "flooded_share",
            "clear_perc",
            "clear_views",
        ],
    )


if __name__ == "__main__":
    main()
