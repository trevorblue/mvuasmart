"""Build ward tables for every Ngao county from geoBoundaries ADM3 + ADM1.

ward_id = <KNBS county code> * 1000 + alphabetical index, matching the ids already
loaded into NgaoDB (Uasin Gishu 27xxx, Garissa 7xxx) so nothing has to be remapped.

Usage: python 01_wards.py <raw_dir_with_adm1/adm3> <out_dir>
"""
import os
import sys

import geopandas as gpd

# KNBS county codes. Uasin Gishu 27 and Garissa 7 reproduce the ids already in NgaoDB.
COUNTIES = {
    "Uasin Gishu": (27, "uasin_gishu"),
    "Garissa": (7, "garissa"),
    "Tana River": (4, "tana_river"),
    "Wajir": (8, "wajir"),
    "Kilifi": (3, "kilifi"),
    "Mandera": (9, "mandera"),
    "Kajiado": (34, "kajiado"),
}

COLS = [
    "ward_id", "county", "ward_name", "centroid_lat", "centroid_lon",
    "area_km2", "geoboundaries_shape_id",
]


def main(raw_dir: str, out_dir: str) -> None:
    adm1 = gpd.read_file(os.path.join(raw_dir, "adm1.geojson"))
    adm3 = gpd.read_file(os.path.join(raw_dir, "adm3.geojson"))

    # Assign each ward to a county by point-in-polygon on a representative point.
    pts = adm3.copy()
    pts["geometry"] = adm3.representative_point()
    joined = gpd.sjoin(
        pts, adm1[["shapeName", "geometry"]].rename(columns={"shapeName": "county"})
    )

    for county, (code, slug) in COUNTIES.items():
        idx = joined[joined.county == county].index
        w = adm3.loc[idx].copy().sort_values("shapeName")
        w["county"] = county
        w["ward_id"] = [code * 1000 + i + 1 for i in range(len(w))]
        w["ward_name"] = w.shapeName.str.replace("'S", "'s")
        cen = w.to_crs(32737).centroid.to_crs(4326)
        w["centroid_lat"] = cen.y.round(6)
        w["centroid_lon"] = cen.x.round(6)
        w["area_km2"] = (w.to_crs(32737).area / 1e6).round(2)
        w["geoboundaries_shape_id"] = w.shapeID

        d = os.path.join(out_dir, slug)
        os.makedirs(d, exist_ok=True)
        w[COLS + ["geometry"]].to_file(os.path.join(d, "wards.geojson"), driver="GeoJSON")
        w[COLS].to_csv(os.path.join(d, "wards.csv"), index=False)
        print(f"{county}: {len(w)} wards -> {d}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
