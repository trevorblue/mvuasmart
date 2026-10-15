"""Garissa 2006 Rift Valley fever replay — the honest version.

What this proves: run day by day with only the data that existed each morning, how many
weeks before the first human case would Ngao have told vets to vaccinate?

Rules of the replay:
* Thresholds live in rules.py and were committed before this script was first run.
* The vegetation baseline is 2000-2005 only, strictly before the outbreak.
* The rain "normal" is 1981-2005 only.
* Vegetation is used on its availability date (composite start + 23 days), not the day
  it describes, because that is when it could really have been seen.
* Counties that had no human cases are scored too, so false alarms are visible.

Reference dates (CDC, MMWR 2007;56(4):73-76):
  30 Nov 2006  index human case, symptom onset, Garissa
  20 Dec 2006  11 deaths reported, investigation launched
  24 Dec 2006  epidemic peak
  08 Jan 2007  livestock vaccination begins

Usage: python replay_rvf.py
"""
from __future__ import annotations

import glob
import json
import os

import pandas as pd

import features as F
import rules as R
import seasons as S

RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
OUT = os.path.join(os.path.dirname(__file__), "artifacts")

BASELINE_YEARS = range(2000, 2006)      # strictly before the outbreak
RAIN_NORMAL_YEARS = range(1981, 2006)

INDEX_CASE = pd.Timestamp("2006-11-30")
INVESTIGATION = pd.Timestamp("2006-12-20")
PEAK = pd.Timestamp("2006-12-24")
VACCINATION = pd.Timestamp("2007-01-08")

# CDC case counts by 2006 district, mapped to today's counties.
CASES_BY_COUNTY = {
    "garissa": 300,          # Garissa 175 + Ijara 125
    "kilifi": 46,            # Kilifi 38 + Malindi 8
    "wajir": 26,
    "tana_river": 16,
    "mandera": 0,            # no cases reported: measures false alarms
}


def load_ndvi(county: str) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(RAW, county, "ngao_ndviraw_*.csv")))
    if not files:
        return pd.DataFrame()
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    for c in ("feature_date", "available_date"):
        df[c] = pd.to_datetime(df[c])
    return df.dropna(subset=["ndvi"]).drop_duplicates(["ward_id", "feature_date"])


def load_rain(county: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily rain rolled to 30-day totals, plus a pre-2006 monthly normal."""
    daily_files = sorted(glob.glob(os.path.join(RAW, county, "raw_chirps_daily_*.csv")))
    daily = pd.concat([pd.read_csv(f) for f in daily_files], ignore_index=True)
    daily["feature_date"] = pd.to_datetime(daily["feature_date"])
    daily = daily.sort_values(["ward_id", "feature_date"])
    daily["rain_30d_mm"] = (
        daily.groupby("ward_id").rain_mm
        .transform(lambda s: s.rolling(30, min_periods=20).sum()).round(2)
    )

    normal = pd.DataFrame()
    monthly_files = sorted(glob.glob(os.path.join(RAW, county, "raw_chirps_monthly_*.csv")))
    if monthly_files:
        m = pd.concat([pd.read_csv(f) for f in monthly_files], ignore_index=True)
        m["month_start"] = pd.to_datetime(m["month"])
        m = m[m.month_start.dt.year.isin(RAIN_NORMAL_YEARS)]
        m["month"] = m.month_start.dt.month
        normal = (
            m.groupby(["ward_id", "month"]).rain_mm.mean()
            .rename("rain_normal_30d_mm").reset_index()
        )
    return daily, normal


def load_static(county: str) -> pd.DataFrame:
    path = os.path.join(RAW, county, f"ngao_static_{county}.csv")
    return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame()


def load_flood(county: str) -> pd.DataFrame:
    """Observed 2006 flooding per ward, computed from MODIS (see 04_ee_export.py)."""
    files = sorted(glob.glob(os.path.join(RAW, county, "ngao_flood_*.csv")))
    return pd.read_csv(files[0]) if files else pd.DataFrame()


def score_county(county: str) -> pd.DataFrame:
    ndvi = load_ndvi(county)
    if ndvi.empty:
        return pd.DataFrame()
    # Only composites up to the replay window: later years exist for the live service.
    ndvi = ndvi[ndvi.feature_date < "2008-01-01"]
    ndvi = F.ndvi_anomaly_vci(ndvi, BASELINE_YEARS)

    daily, normal = load_rain(county)
    ndvi["month"] = ndvi.feature_date.dt.month
    if not normal.empty:
        ndvi = ndvi.merge(normal, on=["ward_id", "month"], how="left")

    scored = R.rvf_risk(
        ndvi, daily, static=load_static(county), flooded=load_flood(county)
    )
    scored["county"] = county
    return scored


def first_act(scored: pd.DataFrame) -> pd.DataFrame:
    """First ACT per ward, dated by when it could have been issued, not by composite."""
    acts = scored[(scored.decision == "ACT") & (scored.available_date >= "2006-07-01")]
    if acts.empty:
        return pd.DataFrame()
    return (
        acts.sort_values("available_date")
        .groupby("ward_id", as_index=False).first()
    )


def main():
    os.makedirs(OUT, exist_ok=True)
    all_scored, summary = [], []

    for county, cases in CASES_BY_COUNTY.items():
        scored = score_county(county)
        if scored.empty:
            print(f"{county}: no vegetation data yet, skipped")
            continue
        all_scored.append(scored)

        acts = first_act(scored)
        window = scored[
            (scored.available_date >= "2006-09-01") & (scored.available_date <= "2007-01-31")
        ]
        n_wards = scored.ward_id.nunique()
        row = {
            "county": county,
            "human_cases_2006": cases,
            "wards": int(n_wards),
            "wards_flagged_ACT": int(len(acts)),
            "first_ACT": None,
            "days_before_index_case": None,
            "days_before_vaccination": None,
            "ward_days_scored": int(len(window)),
        }
        if not acts.empty:
            first = acts.available_date.min()
            row["first_ACT"] = str(first.date())
            row["days_before_index_case"] = int((INDEX_CASE - first).days)
            row["days_before_vaccination"] = int((VACCINATION - first).days)
        summary.append(row)

        tag = "cases" if cases else "NO cases"
        print(
            f"{county:12} ({tag:8} {cases:>3}): "
            f"{row['wards_flagged_ACT']:>2}/{row['wards']} wards ACT"
            + (f", first {row['first_ACT']} "
               f"({row['days_before_index_case']} days before the index case)"
               if row["first_ACT"] else ", never fired")
        )

    if not all_scored:
        return
    scored = pd.concat(all_scored, ignore_index=True)
    pred_path = os.path.join(OUT, "replay_rvf_2006_predictions.csv")
    scored.to_csv(pred_path, index=False)

    summary_df = pd.DataFrame(summary)
    summary_df.to_csv(os.path.join(OUT, "replay_rvf_2006_summary.csv"), index=False)

    # Freeze: record the commit and file hashes so the result cannot be quietly retuned.
    commit = os.popen("git rev-parse --short HEAD").read().strip()
    inputs = sorted(glob.glob(os.path.join(RAW, "*", "ngao_ndviraw_*.csv")))
    manifest = S.freeze("rvf_2006_garissa", pred_path, commit, inputs)

    print(f"\nthresholds from commit {commit}; manifest {os.path.basename(manifest)}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
