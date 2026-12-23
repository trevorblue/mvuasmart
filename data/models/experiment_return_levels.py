"""What return period are Ngao's hand-chosen rainfall thresholds, really?

Why this was run
----------------
Every rainfall threshold in Ngao is a reasoned choice rather than a measured one:
20 mm for a heavy-rain day (ETCCDI R20mm), 40 mm in six hours for flash flooding, and
rain divided by 80 mm and capped for the flood rules. None of them carries an uncertainty
estimate, and none of them is comparable between wards.

The standard way to put a number on a rare rainfall level is extreme value theory: fit a
distribution to the TAIL of the record - the annual maxima - and read off the level
expected once every T years. That is how a "1-in-50-year" rainfall is obtained from a
record shorter than 50 years, and it is the formal answer to the question of how to say
anything quantitative about events rarer than your data.

This script does it two ways and compares them, because the comparison is the point.

What it shows
-------------
1. PER-WARD fits fail. With 9 annual maxima per ward the shape parameter is unconstrained
   and runs from -1.16 to +8.69, producing 25-year return levels up to 3.8e11 mm/day.
   That is not a coding error; it is what fitting a tail to nine points does.

2. POOLING fixes it. Scaling each ward by its own mean annual maximum and pooling gives
   279 station-years, one well-constrained shape parameter, and return levels that are
   all physically sensible. This is the index-flood method, sometimes called trading
   space for time: where one site has too short a record, many similar sites supply the
   shape of the tail and each site supplies its own scale.

3. The thresholds mean different things in different wards. 80 mm/day is a 1-in-6-year
   rainfall in one ward and a 1-in-773-year rainfall in another, so the same constant is
   not the same decision.

Honest limits, which matter as much as the numbers
--------------------------------------------------
* These are return levels of the CHIRPS WARD-MEAN, not of true point rainfall. A ward
  average smooths extremes, and the published evaluations find satellite products miss
  most daily extremes that gauges record. That is the right space to work in anyway,
  because the models consume the ward mean - but the number is not a gauge statistic and
  must never be quoted as one.
* Nine years is short even pooled. 279 station-years supports an estimate out to roughly
  25-50 years, not 100.
* The 31 wards are in one county and share weather, so they are not independent. The
  effective record is less than 279 station-years, and a formal regional frequency
  analysis would test homogeneity and discordancy before pooling rather than assuming it.
  Those tests are not implemented here. This is a demonstration, not a published result.

Usage: python data/models/experiment_return_levels.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import genextreme

RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
ART = os.path.join(os.path.dirname(__file__), "artifacts")

# The thresholds Ngao actually uses, and where each one comes from.
THRESHOLDS = {
    20.0: "A2 heavy-rain label (ETCCDI R20mm)",
    40.0: "B2 flash-flood 6-hour threshold",
    80.0: "A4/B2 rain-term normaliser",
}
MIN_YEARS = 8
RETURN_PERIODS = (2, 5, 10, 25, 50, 100)

# How far a pooled record may be extrapolated, and why this is enforced rather than noted.
#
# The operational target is the "5T rule": about 5 x the return period in station-years, so
# 125 for a 25-year estimate, 250 for 50, 500 for 100. Guidance also warns that uncertainty
# rises sharply below roughly 300 station-years. The first version of this script printed a
# 100-year growth factor from 279 station-years, which the rule does not support, so the
# figure is now withheld instead of being published with a caveat nobody reads.
#
# Two things make the real limit tighter than the arithmetic suggests. Intersite dependence
# "reduces the effective record length" and no source quantifies the discount, so wards in
# one county - which share weather - are worth less than their nominal count. And the
# at-site rule of thumb is to extrapolate no further than 2 x the record length, with a
# floor of 10 years before attempting frequency analysis at all.
STATION_YEARS_PER_RETURN_PERIOD = 5
MIN_STATION_YEARS = 300


def annual_maxima(county: str, min_years: int = MIN_YEARS) -> dict[int, np.ndarray]:
    """Each ward's largest daily ward-mean rainfall per complete year."""
    files = sorted(glob.glob(os.path.join(RAW, county, "raw_chirps_daily_*.csv")))
    if not files:
        raise SystemExit(f"no CHIRPS daily files for {county}")
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    # The live and Earth Engine refills overlap the archive; keep one row per ward-day.
    df = df.drop_duplicates(["ward_id", "feature_date"], keep="last")
    df["feature_date"] = pd.to_datetime(df["feature_date"])
    df = df.dropna(subset=["rain_mm"])
    df["year"] = df["feature_date"].dt.year
    # Drop the current year: a partial year's maximum is not an annual maximum.
    df = df[df.year < df.year.max()]
    out = {}
    for ward, g in df.groupby("ward_id"):
        am = g.groupby("year").rain_mm.max().values
        if len(am) >= min_years:
            out[int(ward)] = am
    return out


def fit_gev(sample: np.ndarray) -> tuple[float, float, float]:
    """Returns (shape, location, scale) in the usual hydrological sign convention.

    scipy parameterises the GEV with c = -shape, so the sign is flipped on the way out.
    A positive shape is a heavy (unbounded) tail; negative is bounded above.
    """
    c, loc, scale = genextreme.fit(sample)
    return -c, loc, scale


def return_level(shape: float, loc: float, scale: float, period: float) -> float:
    return float(genextreme.ppf(1 - 1 / period, -shape, loc, scale))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    a = ap.parse_args()

    ams = annual_maxima(a.county)
    n_years = len(next(iter(ams.values())))
    print(f"{a.county}: {len(ams)} wards x {n_years} complete years of annual maxima\n")

    # ---------------------------------------------------------- 1. per ward
    shapes, rl25 = [], []
    for am in ams.values():
        k, loc, sc = fit_gev(am)
        shapes.append(k)
        rl25.append(return_level(k, loc, sc, 25))
    shapes, rl25 = np.array(shapes), np.array(rl25)
    print("1. PER-WARD FITS -- and why they fail")
    print(f"   shape parameter spans {shapes.min():+.2f} to {shapes.max():+.2f}")
    print(f"   25-year return level: median {np.median(rl25):.0f} mm, "
          f"maximum {rl25.max():.3g} mm")
    print(f"   {(rl25 > 200).sum()} of {len(rl25)} wards give a 25-year level above "
          f"200 mm/day, which is not physical")
    print("   Nine points cannot constrain a tail. This is the failure mode, not a bug.\n")

    # ------------------------------------------------- 2. pooled (index flood)
    scaled = [am / am.mean() for am in ams.values() if am.mean() > 0]
    pool = np.concatenate(scaled)
    k, loc, sc = fit_gev(pool)
    station_years = len(pool)
    supported = [T for T in RETURN_PERIODS
                 if T * STATION_YEARS_PER_RETURN_PERIOD <= station_years]
    withheld = [T for T in RETURN_PERIODS if T not in supported]
    growth = {T: return_level(k, loc, sc, T) for T in supported}
    means = np.array([am.mean() for am in ams.values()])
    print("2. POOLED ACROSS WARDS (index-flood method)")
    print(f"   {len(scaled)} wards x {n_years} years = {station_years} station-years")
    print(f"   one shape parameter: {k:+.3f}")
    if k < 0:
        # Point-rainfall records worldwide give a shape near +0.114 (sd 0.045, 95% inside
        # 0.03 to 0.21). A negative shape means a bounded tail. The likely reason is that
        # this is WARD-MEAN areal rainfall and averaging smooths extremes, while that
        # reference is point station data - expected in direction, unverified in size.
        print(f"     note: negative, where point-rainfall records worldwide centre on "
              f"+0.114. Probably areal smoothing; recorded as an open question.")
    print("   regional growth curve, multiplied by each ward's own mean annual maximum:")
    print("     " + "   ".join(f"{T}yr x{v:.2f}" for T, v in growth.items()))
    if withheld:
        print(f"   WITHHELD: {', '.join(f'{T}yr' for T in withheld)} - the 5T rule needs "
              f"{min(withheld) * STATION_YEARS_PER_RETURN_PERIOD}+ station-years, we have "
              f"{station_years}")
    if station_years < MIN_STATION_YEARS:
        print(f"   CAUTION: below {MIN_STATION_YEARS} station-years, where guidance says "
              f"uncertainty rises sharply. And these wards share weather, so the EFFECTIVE "
              f"record is lower than {station_years} by an amount nobody has quantified.")
    headline = max(supported)
    rl = means * growth[headline]
    print(f"   so the {headline}-year level runs {rl.min():.0f} to {rl.max():.0f} mm/day "
          f"(median {np.median(rl):.0f}) -- all physical\n")

    # --------------------------------------- 3. what our thresholds really are
    print("3. WHAT OUR HAND-CHOSEN THRESHOLDS ACTUALLY ARE")
    table = {}
    for thr, label in THRESHOLDS.items():
        periods = []
        for am in ams.values():
            p = genextreme.sf(thr / am.mean(), -k, loc, sc)
            periods.append(1 / p if p > 0 else np.inf)
        finite = np.array([x for x in periods if np.isfinite(x)])
        table[thr] = {
            "label": label,
            "median_return_period_years": round(float(np.median(finite)), 1),
            "min_years": round(float(finite.min()), 1),
            "max_years": round(float(finite.max()), 1),
        }
        print(f"   {thr:5.0f} mm/day  {label:36}  median {np.median(finite):6.1f} yr"
              f"   range {finite.min():.1f}-{finite.max():.1f} yr")
    print("\n   The same constant is a common event in one ward and a rare one in another,")
    print("   which is the argument for stating thresholds as return periods instead.")

    os.makedirs(ART, exist_ok=True)
    path = os.path.join(ART, f"return_levels_{a.county}.json")
    with open(path, "w") as fh:
        json.dump({
            "county": a.county,
            "wards": len(ams),
            "years_per_ward": n_years,
            "station_years_pooled": int(len(pool)),
            "per_ward_shape_min": round(float(shapes.min()), 3),
            "per_ward_shape_max": round(float(shapes.max()), 3),
            "per_ward_rl25_max": float(rl25.max()),
            "pooled_shape": round(float(k), 4),
            "growth_curve": {str(T): round(v, 4) for T, v in growth.items()},
            "return_periods_withheld": withheld,
            "headline_return_period": headline,
            f"pooled_rl{headline}_mm_by_ward": {
                str(w): round(float(m * growth[headline]), 1) for w, m in zip(ams, means)},
            "thresholds": {str(t): v for t, v in table.items()},
            "caveats": [
                "return levels of the CHIRPS WARD MEAN, not of point rainfall; never quote "
                "these as gauge statistics",
                f"{station_years} station-years supports up to {headline}-year estimates "
                f"under the 5T rule; longer periods are withheld, not estimated",
                "wards in one county share weather, so the effective record is lower than "
                "the nominal count by an unquantified amount",
                "homogeneity, discordancy and goodness-of-fit tests (Hosking and Wallis) "
                "are NOT implemented here; R's lmomRFA is the reference implementation and "
                "has no Python equivalent",
                "an Ethiopian regional study warns the index-flood method may overpredict "
                "quantiles in arid regions, which includes the herder counties",
            ],
        }, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
