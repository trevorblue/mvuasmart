"""C1: cholera conditions index, at county level, with no invented ward precision.

The blueprint's C1 trigger is "high conditions index plus flooding or an outbreak in a
neighbouring ward". Two parts of that are not available and one is:

  conditions index        buildable. Flooding, standing water, population density and
                          the state of the rains are all on disk per ward.
  outbreak nearby         only at COUNTY level. The finest public geography for Kenya
                          cholera cases is the county, from the WHO AFRO weekly
                          bulletins (see data/reference/cholera/README.md).
  ward-level case counts  not public. Needs Ministry of Health line lists.

So this module does what the data supports and refuses the rest. It emits a county-level
risk, and its ward column exists only to say which wards contributed the conditions
part. `geography = "county"` is on every row, so no screen can quietly present it as a
ward figure.

What the conditions index is made of, and why each term
------------------------------------------------------
Cholera after flooding is a water and sanitation story: faecal contamination of drinking
water, made worse by crowding and by surface water that does not drain.

    flood_term        the share of the county newly flooded, or its flood
                      susceptibility when no event is measured. Floods contaminate
                      shallow wells and displace people.
    standing_water    JRC long-run surface water occurrence. Water that sits is water
                      people use.
    density_term      population per square kilometre, from WorldPop, log-scaled.
                      Transmission needs people.
    rain_term         30-day rainfall against the county normal. Wet season, not dry.

Honesty
-------
**This index is NOT calibrated against cholera cases.** With two bulletins extracted it
cannot be. It is a published-mechanism weighting, so it is a conditions index and must
be labelled one. `calibrated = "no"` is on every row, and `probability` is deliberately
left null: a number between 0 and 1 here would look like a probability of an outbreak,
which it is not.

What would make it a real forecast: enough bulletins to have a case history per county
per week, then fit the weights and score it leave-one-outbreak-out. The scraper for that
exists; it needs the bulletin back-catalogue extracted.

Usage: python cholera_risk.py --as-of 2026-10-15
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd

DATA = os.path.join(os.path.dirname(__file__), "..")
RAW = os.path.join(DATA, "raw_exports")
REF = os.path.join(DATA, "reference", "cholera")
ARTIFACTS = os.path.join(os.path.dirname(__file__), "artifacts")

# Weights are a reading of the published mechanism, not a fit. They are equal-ish on
# purpose: pretending to a tuned weighting we have not validated would be worse.
W_FLOOD, W_WATER, W_DENSITY, W_RAIN = 0.35, 0.20, 0.25, 0.20

# MEASURED 22 Dec 2026, and it is a finding about this index rather than about its inputs.
#
# Fixing the rain term exposed what the index is actually made of. Across all 171 wards, the
# contribution each component makes to the final number:
#
#     component        weight   range contributed      mean
#     flood_term        0.35    0.000 to 0.114        0.033
#     standing_water    0.20    0.000 to 0.084        0.002
#     density_term      0.25    0.047 to 0.250        0.210
#     rain_term         0.20    0.000 to 0.168        0.011
#
# The weights say flooding matters most. The DATA says population density is carrying almost
# the whole index: it contributes a mean of 0.210 out of a possible 0.250, while the other
# three average 0.046 between them. The flood and standing-water terms are near zero because
# the underlying fractions are small almost everywhere, and the rain term is near zero because
# most counties currently sit inside its quiet zone.
#
# So C1 is, in practice, A POPULATION DENSITY RANKING with small adjustments - not the
# four-factor assessment its weights describe. A weight only matters if the term it multiplies
# actually varies.
#
# Two consequences that must not be glossed over:
#
#   1. The WATCH threshold of 0.35 was chosen against the OLD index scale, where the monotonic
#      rain term added roughly 0.05 to 0.07 to every ward regardless of conditions. On the
#      corrected scale the index now runs 0.102 to 0.421, so the same threshold selects a
#      different and much smaller set: 30 wards where it previously selected 140. That shift
#      is a consequence of changing the scale, NOT evidence that risk fell.
#      The threshold has to be re-derived, and it has not been.
#
#   2. Rescaling the terms or re-tuning the weights would be treating the symptom. The real
#      answer is docs/ACCURACY_CORRECTION.md's recommendation and the action list's item D4:
#      adopt the WHO Global Task Force hotspot method, which scores a small number of
#      indicators against a published priority threshold and has institutional backing,
#      instead of four weights we chose ourselves.
#
# Until then C1's decision column should be read as a ranking and not as a level.

HIGH, WATCH = 0.60, 0.35


def load_static() -> pd.DataFrame:
    """Ward static layers for the Ngao counties only.

    The national exports under _kenya00.._kenya05 cover all 47 counties and are used by
    the calibration test. They also contain the Ngao counties, so globbing everything
    counted each of those wards twice and doubled their population - Mandera showed 60
    wards instead of 30. The national chunks are excluded here on purpose.
    """
    files = [
        f for f in glob.glob(os.path.join(RAW, "*", "ngao_static_*.csv"))
        if "_kenya" not in os.path.basename(os.path.dirname(f))
    ]
    d = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    return d.drop_duplicates(subset=["ward_id"])


def load_flood() -> pd.DataFrame:
    """Mean newly flooded share per ward across every measured event."""
    files = glob.glob(os.path.join(RAW, "*", "ngao_flood_*.csv"))
    if not files:
        return pd.DataFrame()
    d = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    return d.groupby("ward_id", as_index=False).flooded_frac.mean()


def load_recent_rain(as_of: pd.Timestamp) -> pd.DataFrame:
    """30-day rain to the as-of date against the ward's long-run monthly normal."""
    rows, normals = [], []
    for county_dir in sorted(glob.glob(os.path.join(RAW, "*"))):
        if not os.path.isdir(county_dir):
            continue
        # Sorted, so a county's raw_chirps_daily_live.csv comes after its archive files
        # and wins the de-duplication below.
        for f in sorted(glob.glob(os.path.join(county_dir, "raw_chirps_daily_*.csv"))):
            d = pd.read_csv(f)
            d["feature_date"] = pd.to_datetime(d["feature_date"])
            rows.append(d[["ward_id", "feature_date", "rain_mm"]])
        for f in glob.glob(os.path.join(county_dir, "raw_chirps_monthly_*.csv")):
            m = pd.read_csv(f)
            m["month_start"] = pd.to_datetime(m["month"])
            m["month_num"] = m.month_start.dt.month
            normals.append(m[["ward_id", "month_num", "rain_mm"]])
    if not rows:
        return pd.DataFrame()

    daily = pd.concat(rows, ignore_index=True).drop_duplicates(
        ["ward_id", "feature_date"], keep="last")
    window = daily[(daily.feature_date <= as_of)
                   & (daily.feature_date > as_of - pd.Timedelta(days=30))]
    got = window.groupby("ward_id", as_index=False).rain_mm.sum().rename(
        columns={"rain_mm": "rain_30d_mm"})
    if not normals:
        got["rain_ratio"] = np.nan
        return got
    norm = pd.concat(normals, ignore_index=True)
    norm = norm[norm.month_num == as_of.month].groupby(
        "ward_id", as_index=False).rain_mm.mean().rename(columns={"rain_mm": "rain_normal_mm"})
    out = got.merge(norm, on="ward_id", how="left")
    out["rain_ratio"] = out.rain_30d_mm / out.rain_normal_mm.replace(0, np.nan)
    return out


def load_outbreak_history() -> dict[str, dict]:
    """Counties named in a past WHO cholera bulletin, from the regional OEW series.

    This is HISTORY, not current cases, and the two must not be mixed. A county named
    in the 2022-23 outbreak is a county where cholera has demonstrably taken hold when
    conditions allowed; it says nothing about whether anyone is sick there today.

    So it raises susceptibility and it does NOT satisfy the blueprint's "outbreak in a
    neighbouring ward" condition for ACT. Only a current case count can do that, and we
    hold none for 2026.

    Source: data/pipelines/09_oew_kenya_rows.py over the bulletins fetched by 08.
    """
    path = os.path.join(REF, "kenya_oew_rows.csv")
    if not os.path.exists(path):
        return {}
    d = pd.read_csv(path)
    d = d[(d.get("disease") == "Cholera") & d.get("counties_named").notna()]
    out: dict[str, dict] = {}
    for _, r in d.iterrows():
        for county in str(r["counties_named"]).split(";"):
            county = county.strip()
            if not county:
                continue
            prev = out.get(county, {"bulletins": 0, "peak_national_cases": 0})
            prev["bulletins"] += 1
            prev["peak_national_cases"] = max(
                prev["peak_national_cases"], int(r.get("cases_total") or 0)
            )
            prev["last_seen"] = f"{int(r['year'])} week {int(r['week'])}"
            out[county] = prev
    return out


# A reported case raises C1 to ACT only while it is CURRENT. Without this window a 2025
# bulletin would keep a county at "cases reported" for ever, which is the same mistake as
# reading a past outbreak as a present one (see load_outbreak_history).
CASES_CURRENT_DAYS = 60


def load_county_cases(as_of: pd.Timestamp | None = None) -> pd.DataFrame:
    path = os.path.join(REF, "kenya_cholera_by_county.csv")
    if not os.path.exists(path):
        return pd.DataFrame()
    d = pd.read_csv(path)
    if as_of is not None and "bulletin_date" in d:
        when = pd.to_datetime(d["bulletin_date"], errors="coerce", dayfirst=True)
        d = d[(when <= as_of) & (when > as_of - pd.Timedelta(days=CASES_CURRENT_DAYS))]
    if d.empty:
        return pd.DataFrame(columns=["county", "cases_cumulative"])
    return d.groupby("county", as_index=False).cases_cumulative.max()


def newest_rain_date() -> pd.Timestamp | None:
    """The newest day any CHIRPS file on disk covers. C1's rain term cannot be newer."""
    newest = None
    for f in glob.glob(os.path.join(RAW, "*", "raw_chirps_daily_*.csv")):
        d = pd.read_csv(f, usecols=["feature_date"])
        if d.empty:
            continue
        m = pd.to_datetime(d.feature_date).max()
        newest = m if newest is None or m > newest else newest
    return newest


# Which months the short rains cover. October to December rain is the one that raises
# cholera risk in Kenya; April to June rain is associated with LOWER risk.
SHORT_RAINS_MONTHS = (10, 11, 12)
LONG_RAINS_MONTHS = (4, 5, 6)
# Below this share of normal rainfall, water scarcity itself becomes the hazard.
DROUGHT_RATIO = 0.6


def rain_term(rain_ratio: pd.Series, as_of: pd.Timestamp) -> pd.Series:
    """Rainfall's contribution to cholera risk, which is NOT one-directional.

    CHANGED 22 Dec 2026, because the previous version was measurably wrong in at least one
    season. It was:

        rain_term = (rain_ratio / 2).clip(0, 1)

    - more rain always meant more risk, in every month, with no upper turning point. Three
    findings from the Kenyan literature say that shape is incorrect:

    1. The relationship is SEASONAL and reverses sign. October-December rainfall raises
       cholera risk; April-June rainfall is associated with LOWER risk. A single monotonic
       term cannot represent both, and gets one of the two seasons backwards all year.

    2. Kenya's 2022 outbreak was DROUGHT-driven. Water scarcity forces people onto unsafe
       sources, so the risk curve turns back up at the dry end. A term that only rises with
       rainfall scores a drought outbreak as low risk - which is the 2022 failure case.

    3. There is a documented pathology in warning matrices where the warning level falls as
       hazard rises. A monotonic rain term inside a season where the sign is negative is an
       instance of it.

    So the shape here is a U, rotated by season: high risk when rain is far above normal in
    the short rains, high risk when rain is far below normal in any season, and lowest in
    between. **The shape and the turning points are OURS**, inferred from the direction of
    the published findings rather than fitted - there is no calibration data for C1 and there
    cannot be, for the reasons in this module's docstring. They are stated here so a reader
    can disagree with a specific number rather than with a black box.
    """
    ratio = pd.to_numeric(rain_ratio, errors="coerce").fillna(1.0)
    month = as_of.month

    # The wet arm: rain above normal. Full weight in the short rains, when flooding
    # contaminates shallow wells; suppressed in the long rains, where the published
    # association runs the other way.
    wet = ((ratio - 1.0) / 1.0).clip(0, 1)
    if month in SHORT_RAINS_MONTHS:
        wet_weight = 1.0
    elif month in LONG_RAINS_MONTHS:
        wet_weight = 0.0           # published association is with LOWER risk
    else:
        wet_weight = 0.5           # outside both named seasons, no directional evidence

    # The dry arm: water scarcity as its own hazard, which is how 2022 happened.
    # Rises from zero at DROUGHT_RATIO of normal to full weight at no rain at all.
    dry = ((DROUGHT_RATIO - ratio) / DROUGHT_RATIO).clip(0, 1)

    # Whichever arm is active dominates; they cannot both be high for the same ratio.
    return pd.Series(np.maximum(wet_weight * wet, dry), index=rain_ratio.index).clip(0, 1).round(4)


def conditions_index(as_of: pd.Timestamp) -> pd.DataFrame:
    static = load_static()
    flood = load_flood()
    rain = load_recent_rain(as_of)

    df = static.copy()
    if not flood.empty:
        df = df.merge(flood, on="ward_id", how="left")
    else:
        df["flooded_frac"] = np.nan
    if not rain.empty:
        df = df.merge(rain[["ward_id", "rain_30d_mm", "rain_ratio"]], on="ward_id", how="left")
    else:
        df["rain_30d_mm"] = np.nan
        df["rain_ratio"] = np.nan

    # Fall back to susceptibility where no flood event was measured for that ward.
    occ = df.get("water_occurrence_pct", pd.Series(0, index=df.index)).fillna(0)
    often = df.get("frac_often_water", pd.Series(0, index=df.index)).fillna(0)
    susceptibility = (0.5 * (occ.clip(0, 20) / 20) + 0.5 * (often.clip(0, 0.2) / 0.2))
    df["flood_term"] = df["flooded_frac"].fillna(susceptibility).clip(0, 1)
    df["standing_water"] = susceptibility.clip(0, 1)

    pop = df.get("population_2020_sum", pd.Series(np.nan, index=df.index))
    df["density_term"] = (np.log1p(pop.fillna(0)) / np.log1p(pop.max() or 1)).clip(0, 1)
    df["rain_term"] = rain_term(df["rain_ratio"], as_of)

    df["conditions_index"] = (
        W_FLOOD * df.flood_term
        + W_WATER * df.standing_water
        + W_DENSITY * df.density_term
        + W_RAIN * df.rain_term
    ).round(4)
    return df


def county_risk(as_of: pd.Timestamp) -> pd.DataFrame:
    wards = conditions_index(as_of)
    cases = load_county_cases(as_of)

    agg = wards.groupby("county", as_index=False).agg(
        wards=("ward_id", "nunique"),
        conditions_index=("conditions_index", "mean"),
        worst_ward_index=("conditions_index", "max"),
        mean_flood_term=("flood_term", "mean"),
        population=("population_2020_sum", "sum"),
    )
    agg["conditions_index"] = agg.conditions_index.round(4)

    if not cases.empty:
        agg = agg.merge(cases, on="county", how="left")
        agg["cases_reported"] = agg.cases_cumulative.fillna(0).astype(int)
        agg = agg.drop(columns=["cases_cumulative"])
    else:
        agg["cases_reported"] = 0

    hist = load_outbreak_history()
    agg["past_outbreak"] = agg.county.map(lambda c: "Y" if c in hist else "N")
    agg["past_outbreak_last_seen"] = agg.county.map(
        lambda c: hist.get(c, {}).get("last_seen")
    )
    # A documented past outbreak raises the conditions index by a tenth of the gap to 1.
    # Deliberately small: it is evidence that cholera can establish here, not evidence
    # that it is here now.
    agg["conditions_index"] = np.where(
        agg.past_outbreak.eq("Y"),
        (agg.conditions_index + 0.10 * (1 - agg.conditions_index)).round(4),
        agg.conditions_index,
    )

    # The blueprint wants conditions AND (flooding OR an outbreak nearby). Reported
    # cases raise the level; they do not create risk on their own, and conditions alone
    # can only reach WATCH, because conditions are not an outbreak.
    has_cases = agg.cases_reported > 0
    agg["decision"] = np.where(
        (agg.conditions_index >= WATCH) & has_cases, "ACT",
        np.where(agg.conditions_index >= WATCH, "WATCH", "NONE"),
    )
    agg["alert_type"] = "C1"
    agg["geography"] = "county"
    agg["calibrated"] = "no"
    agg["probability"] = np.nan        # deliberately null: see the module docstring
    agg["as_of"] = as_of.date().isoformat()
    agg["reason"] = np.where(
        has_cases,
        "wet, flood-prone, populated conditions AND cholera cases reported in this county",
        np.where(
            agg.past_outbreak.eq("Y"),
            "wet, flood-prone, populated conditions; cholera established here in a past "
            "outbreak (" + agg.past_outbreak_last_seen.fillna("") + "); no current cases held",
            "wet, flood-prone, populated conditions; no reported cases in this county",
        ),
    )
    return agg.sort_values("conditions_index", ascending=False).reset_index(drop=True)


def expand_to_wards(county_rows: pd.DataFrame) -> pd.DataFrame:
    """Repeat each county's figure on every ward in it, labelled as a county figure.

    The dashboard draws by ward, and C1 is a county assessment. Those two facts have to
    be reconciled somewhere, and the honest reconciliation is to give every ward in a
    county the SAME value and say on the row that it is the county's.

    What this is NOT is a ward-level estimate. `ward_value_is_county_level` is 'Y' on
    every row and `geography` stays 'county', so a screen can colour all 30 Garissa
    wards and still say "Garissa County" when one is clicked. What must never appear is
    a per-ward cholera number that differs between wards, because nothing in the public
    data supports one.
    """
    static = load_static()[["ward_id", "ward_name", "county"]].drop_duplicates()
    out = static.merge(county_rows, on="county", how="inner")
    out["ward_value_is_county_level"] = "Y"
    out["display_label"] = out["county"] + " County"
    return out.sort_values(["county", "ward_name"]).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", required=True)
    a = ap.parse_args()
    as_of = pd.Timestamp(a.as_of)

    out = county_risk(as_of)
    print(f"C1 cholera conditions index, as of {as_of.date()}  "
          f"(COUNTY level, NOT calibrated to cases)\n")
    cols = ["county", "wards", "conditions_index", "worst_ward_index",
            "cases_reported", "decision"]
    print(out[cols].to_string(index=False))
    print(f"\nreported-case source: {os.path.join(REF, 'kenya_cholera_by_county.csv')}")
    print("probability is null on every row on purpose: this is a conditions index,")
    print("not a calibrated outbreak probability.")

    os.makedirs(ARTIFACTS, exist_ok=True)
    path = os.path.join(ARTIFACTS, f"cholera_risk_{as_of.date().isoformat()}.csv")
    out.to_csv(path, index=False)
    print(f"\nwrote {path}")

    wards = expand_to_wards(out)
    wpath = os.path.join(ARTIFACTS, f"cholera_risk_by_ward_{as_of.date().isoformat()}.csv")
    wards.to_csv(wpath, index=False)
    print(f"wrote {len(wards)} ward rows -> {wpath}")
    print("every ward row carries the COUNTY value, flagged "
          "ward_value_is_county_level=Y, so a ward map can be drawn without "
          "inventing ward-level precision")


if __name__ == "__main__":
    main()
