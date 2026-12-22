"""Build an as-of-date ward drought-monitoring status from available MODIS NDVI.

This is an observed vegetation-condition indicator, not a drought forecast or
probability. NDVI records are filtered by publication availability before scoring.
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from features import ndvi_anomaly_vci

# A ward needs enough cropland, grassland or shrubland for a vegetation index to mean
# anything. Below this share the ward average is dominated by roofs, roads and bare
# ground, whose greenness never recovers, so a drought class there would be an artefact
# of how built-up the ward is. Measured on Uasin Gishu: VCI3M correlates -0.64 with
# built-up fraction before this gate is applied.
MIN_VEG_FRACTION = 0.40


DATA_DIR = Path(__file__).resolve().parents[1]
RAW_EXPORTS = DATA_DIR / "raw_exports"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
REQUIRED_COLUMNS = {
    "ward_id",
    "feature_date",
    "available_date",
    "ndvi",
}


def classify_vci3m(value: float) -> str:
    """Map VCI3M onto the NDMA drought-condition classes recorded in FORMULAS.md."""
    if value < 10:
        return "extreme"
    if value < 21:
        return "severe"
    if value < 35:
        return "moderate"
    if value < 50:
        return "normal"
    return "wet"


def detrend_ndvi(
    ndvi: pd.DataFrame, baseline_years: range | list[int], reference_year: int
) -> pd.DataFrame:
    """Remove each ward's long-term NDVI trend, levelling history to `reference_year`.

    Uasin Gishu has been getting greener for twenty years as farming intensified, by
    about +0.02 to +0.036 NDVI per decade in rural wards, while the wards that Eldoret
    town expanded into got less green. A raw Kogan VCI compares today against the
    historical minimum and maximum, so any ward with a trend sits permanently near one
    end of its own range: the greening wards look wet every year and the urbanising
    wards look droughted every year, whatever the rainfall did. Measured effect: the
    ward NDVI trend correlates -0.773 with built-up fraction.

    The correction fits, per ward, an additive model of a seasonal cycle by composite
    day-of-year plus a straight-line trend in years, then shifts every past observation
    onto the reference year's level. Only `baseline_years` are used to fit, so no future
    information enters. Afterwards VCI compares like against like.
    """
    out = ndvi.copy()
    out["_year"] = out["feature_date"].dt.year
    out["_doy"] = out["feature_date"].dt.dayofyear
    years = set(baseline_years)
    adjusted, slopes = [], {}

    for ward_id, group in out.groupby("ward_id", sort=False):
        group = group.copy()
        base = group.loc[group["_year"].isin(years)].dropna(subset=["ndvi"])
        slope = 0.0
        if len(base) >= 30:
            seasonal = base.groupby("_doy")["ndvi"].transform("mean")
            slope = float(
                np.polyfit(base["_year"] - reference_year, base["ndvi"] - seasonal, 1)[0]
            )
        slopes[ward_id] = slope
        group["ndvi"] = group["ndvi"] - slope * (group["_year"] - reference_year)
        group["ndvi_trend_per_decade"] = round(slope * 10, 5)
        adjusted.append(group)

    result = pd.concat(adjusted).drop(columns=["_year", "_doy"])
    return result.loc[ndvi.index]


def calculate_drought_status(
    ndvi: pd.DataFrame,
    as_of: date | str,
    baseline_years: range | list[int] = range(2001, 2021),
    detrend: bool = True,
    veg_fraction: pd.Series | None = None,
) -> pd.DataFrame:
    """Return the latest available full six-composite VCI3M status for each ward.

    A VCI3M below 35 is marked as an NDMA-threshold drought watch. The function
    makes no rainfall forecast, flood prediction, or farmer-specific recommendation.
    """
    as_of_date = pd.Timestamp(date.fromisoformat(as_of) if isinstance(as_of, str) else as_of)
    missing = REQUIRED_COLUMNS.difference(ndvi.columns)
    if missing:
        raise ValueError(f"NDVI input is missing required columns: {sorted(missing)}")
    if not baseline_years:
        raise ValueError("baseline_years must contain at least one year")
    if max(baseline_years) >= as_of_date.year:
        raise ValueError("VCI baseline years must end before the as-of year")

    available = ndvi.copy()
    available["feature_date"] = pd.to_datetime(available["feature_date"], errors="raise")
    available["available_date"] = pd.to_datetime(available["available_date"], errors="raise")
    available["ndvi"] = pd.to_numeric(available["ndvi"], errors="coerce")
    available = available.loc[
        (available["available_date"] <= as_of_date)
        & (available["feature_date"] <= as_of_date)
    ].copy()
    if available.empty:
        raise ValueError(f"No NDVI observations were available by {as_of_date.date()}")
    if available.duplicated(["ward_id", "feature_date"]).any():
        raise ValueError("NDVI input has duplicate ward_id/feature_date observations")

    if detrend:
        available = detrend_ndvi(available, baseline_years, as_of_date.year)

    scored = ndvi_anomaly_vci(available, baseline_years).sort_values(
        ["ward_id", "feature_date"]
    )
    scored["vci3m"] = (
        scored.groupby("ward_id", sort=False)["vci"]
        .transform(lambda values: values.rolling(window=6, min_periods=6).mean())
        .round(1)
    )
    window_start = scored.groupby("ward_id", sort=False)["feature_date"].shift(5)
    gap_days = (scored["feature_date"] - window_start).dt.days
    scored.loc[gap_days > 120, "vci3m"] = np.nan
    latest = scored.groupby("ward_id", sort=False).tail(1).copy()
    latest["drought_class"] = np.where(
        latest["vci3m"].isna(),
        "insufficient_data",
        latest["vci3m"].map(classify_vci3m),
    )
    latest["trigger_status"] = np.where(
        latest["vci3m"].isna(),
        "not_assessed",
        np.where(latest["vci3m"] < 35, "drought_watch", "no_drought_trigger"),
    )
    latest["indicator"] = "observed_vci3m"
    latest["forecast_probability"] = np.nan

    # Refuse a drought class where there is too little farmland or grazing land to look at.
    if veg_fraction is not None:
        latest["veg_fraction"] = latest["ward_id"].map(veg_fraction).astype(float)
        too_urban = latest["veg_fraction"] < MIN_VEG_FRACTION
        latest.loc[too_urban, "drought_class"] = "not_assessed_insufficient_vegetation"
        latest.loc[too_urban, "trigger_status"] = "not_assessed"
        latest.loc[too_urban, "vci3m"] = np.nan

    columns = [
        column
        for column in (
            "ward_id",
            "ward_name",
            "county",
            "feature_date",
            "available_date",
            "ndvi",
            "vci",
            "vci3m",
            "veg_fraction",
            "ndvi_trend_per_decade",
            "drought_class",
            "trigger_status",
            "indicator",
            "forecast_probability",
        )
        if column in latest.columns
    ]
    return latest[columns].sort_values("ward_id").reset_index(drop=True)


def load_veg_fraction(county: str) -> pd.Series | None:
    """Share of each ward that is cropland, grassland or shrubland, from the static export."""
    path = RAW_EXPORTS / county / f"ngao_static_{county}.csv"
    if not path.exists():
        return None
    static = pd.read_csv(path)
    cols = ["frac_cropland", "frac_grassland", "frac_shrubland"]
    if not set(cols).issubset(static.columns):
        return None
    return static.set_index("ward_id")[cols].sum(axis=1)


def load_county_ndvi(county: str, allow_unmasked: bool = False) -> pd.DataFrame:
    """Load all county NDVI export chunks, preferring the vegetation-masked export.

    `ngao_ndvimasked_*` averages NDVI over cropland, grassland and shrubland only.
    `ngao_ndviraw_*` averages every pixel, towns included, which makes the index track
    built-up area instead of drought, so it is refused unless explicitly allowed.
    """
    county_dir = RAW_EXPORTS / county
    files = sorted(county_dir.glob("ngao_ndvimasked_*.csv"))
    if not files:
        if not allow_unmasked:
            raise FileNotFoundError(
                f"No vegetation-masked NDVI export for {county!r} in {county_dir}. "
                f"Run: python data/pipelines/04_ee_export.py ndvi_raw --county {county} "
                "--start 2001-01-01 --end 2026-10-14 --fetch"
            )
        files = sorted(county_dir.glob("ngao_ndviraw_*.csv"))
    if not files:
        raise FileNotFoundError(f"No NDVI exports found for county {county!r} in {county_dir}")
    frames = [pd.read_csv(path) for path in files]
    out = pd.concat(frames, ignore_index=True)
    # The live refresh writes ngao_ndvimasked_<county>_live.csv, which overlaps the
    # archive by a few composites. calculate_drought_status refuses duplicates outright,
    # so keep one row per ward-composite: the last file's, which is the live one.
    return out.drop_duplicates(["ward_id", "feature_date"], keep="last").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--county", required=True, help="County folder under data/raw_exports")
    parser.add_argument("--as-of", required=True, help="Availability cutoff date, YYYY-MM-DD")
    parser.add_argument("--output", type=Path, help="CSV output path")
    parser.add_argument("--allow-unmasked", action="store_true",
                        help="fall back to the all-pixel NDVI export; for comparison only")
    args = parser.parse_args()

    result = calculate_drought_status(
        load_county_ndvi(args.county, allow_unmasked=args.allow_unmasked),
        args.as_of,
        veg_fraction=load_veg_fraction(args.county),
    )
    output = args.output or ARTIFACTS / f"drought_status_{args.county}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    print(f"Wrote {len(result)} ward statuses to {output}")


if __name__ == "__main__":
    main()
