"""Wajir 2018 Rift Valley fever replay — the independent test of the B3 rule.

Why this file exists
--------------------
The B3 rule was adjusted four times while looking at the 2006-07 Garissa outbreak,
so the 2006 replay cannot measure whether the rule works. It only shows that a rule
can be fitted to an outbreak whose answer is already known.

This script runs the SAME rule, with every threshold exactly as committed, against a
different outbreak it has never been shown: Wajir and Marsabit, June 2018.

Pre-registered choices
----------------------
Everything below was written down and committed BEFORE this script was first run, so
the result cannot be arrived at by trying options until one looks good.

1. No constant in rules.py may be changed. The file hash is recorded in the output.
2. NDVI baseline: every masked composite year strictly before the outbreak year,
   2001-2017. This is the same construction as the 2006 replay, which used every
   available year before 2006.
3. Rain normal: 1981-2017, again every year strictly before the outbreak.
4. Habitat amplifier: terrain and long-run surface water only, with no observed flood
   extent. Flood extent has to be measured over a window, and any window covering the
   2018 long rains ends after the first human case, which would let the result use
   information the alert could not have had. Terrain and the 1984-2021 water record do
   not change through the season, so they leak nothing.
5. Vegetation is used on its availability date (composite start + 23 days), never on
   the date it describes.
6. Counties with no reported cases are scored too, so false alarms are visible.
7. The result is reported whatever it is, including "never fired".

Reference dates (WHO Disease Outbreak News, 18 June 2018; Kenya MoH)
  late May 2018  community surveillance flags livestock abortions and deaths
  02 Jun 2018    index human case admitted in Wajir, died the same day
  04 Jun 2018    two relatives admitted
  06 Jun 2018    first laboratory confirmation
  08 Jun 2018    Ministry of Health declares the outbreak
  16 Jun 2018    26 human cases (24 Wajir, 2 Marsabit), 6 deaths

Usage: python replay_rvf_2018.py
"""
from __future__ import annotations

import glob
import hashlib
import json
import os

import pandas as pd

import features as F
import rules as R

RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
OUT = os.path.join(os.path.dirname(__file__), "artifacts")

BASELINE_YEARS = range(2001, 2018)        # strictly before the outbreak
RAIN_NORMAL_YEARS = range(1981, 2018)

LIVESTOCK_SIGNS = pd.Timestamp("2018-05-25")   # reported as late May
INDEX_CASE = pd.Timestamp("2018-06-02")
CONFIRMATION = pd.Timestamp("2018-06-06")
DECLARATION = pd.Timestamp("2018-06-08")

WINDOW_START = pd.Timestamp("2018-01-01")
WINDOW_END = pd.Timestamp("2018-07-31")

# Human cases by county, WHO DON 18 June 2018. Marsabit is not in our ward set.
CASES_BY_COUNTY = {
    "wajir": 24,
    "garissa": 0,
    "mandera": 0,
    "tana_river": 0,
    "kilifi": 0,
}


def load_ndvi(county: str) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(RAW, county, "ngao_ndvimasked_*.csv")))
    if not files:
        return pd.DataFrame()
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    for c in ("feature_date", "available_date"):
        df[c] = pd.to_datetime(df[c])
    df = df.dropna(subset=["ndvi"]).drop_duplicates(["ward_id", "feature_date"])
    return df[df.feature_date < "2019-01-01"]


def load_rain(county: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    daily_files = [
        f for f in sorted(glob.glob(os.path.join(RAW, county, "raw_chirps_daily_*.csv")))
        if "2017-06-01" in f
    ]
    if not daily_files:
        return pd.DataFrame(), pd.DataFrame()
    daily = pd.concat([pd.read_csv(f) for f in daily_files], ignore_index=True)
    daily["feature_date"] = pd.to_datetime(daily["feature_date"])
    daily = daily.sort_values(["ward_id", "feature_date"])
    daily["rain_30d_mm"] = (
        daily.groupby("ward_id").rain_mm
        .transform(lambda s: s.rolling(30, min_periods=20).sum()).round(2)
    )

    normal = pd.DataFrame()
    monthly = [
        f for f in sorted(glob.glob(os.path.join(RAW, county, "raw_chirps_monthly_*.csv")))
        if "2017-12-01" in f
    ]
    if monthly:
        m = pd.concat([pd.read_csv(f) for f in monthly], ignore_index=True)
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


def score_county(county: str) -> pd.DataFrame:
    ndvi = load_ndvi(county)
    daily, normal = load_rain(county)
    if ndvi.empty or daily.empty:
        return pd.DataFrame()

    ndvi = F.ndvi_anomaly_vci(ndvi, BASELINE_YEARS)
    ndvi["month"] = ndvi.feature_date.dt.month
    if not normal.empty:
        ndvi = ndvi.merge(normal, on=["ward_id", "month"], how="left")

    # flooded is deliberately empty: see pre-registered choice 4.
    scored = R.rvf_risk(
        ndvi, daily, static=load_static(county), flooded=pd.DataFrame()
    )
    scored["county"] = county
    return scored


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    rules_hash = hashlib.sha256(
        open(os.path.join(os.path.dirname(__file__), "rules.py"), "rb").read()
    ).hexdigest()
    commit = os.popen("git rev-parse --short HEAD").read().strip()
    print(f"rules.py sha256 {rules_hash[:16]}  commit {commit}")
    print(f"thresholds: NDVI_ANOM={R.RVF_NDVI_ANOM} WEEKS={R.RVF_NDVI_WEEKS} "
          f"RAIN_RATIO={R.RVF_RAIN_RATIO} ACT={R.RVF_ACT} WATCH={R.RVF_WATCH}\n")

    all_scored, summary = [], []
    for county, cases in CASES_BY_COUNTY.items():
        scored = score_county(county)
        if scored.empty:
            print(f"{county:12} no data, skipped")
            continue
        win = scored[
            (scored.available_date >= WINDOW_START) & (scored.available_date <= WINDOW_END)
        ]
        all_scored.append(win)

        acts = win[win.decision == "ACT"]
        watch = win[win.decision == "WATCH"]
        row = {
            "county": county,
            "human_cases_2018": cases,
            "wards": int(scored.ward_id.nunique()),
            "wards_ACT": int(acts.ward_id.nunique()),
            "wards_WATCH": int(watch.ward_id.nunique()),
            "first_ACT": None,
            "first_WATCH": None,
            "days_before_index_case": None,
            "days_before_livestock_signs": None,
        }
        if not watch.empty:
            row["first_WATCH"] = str(watch.available_date.min().date())
        if not acts.empty:
            first = acts.available_date.min()
            row["first_ACT"] = str(first.date())
            row["days_before_index_case"] = int((INDEX_CASE - first).days)
            row["days_before_livestock_signs"] = int((LIVESTOCK_SIGNS - first).days)
        summary.append(row)

        tag = f"{cases} cases" if cases else "NO cases"
        msg = (f"{county:12} ({tag:9}): ACT {row['wards_ACT']:>2}/{row['wards']}, "
               f"WATCH {row['wards_WATCH']:>2}")
        if row["first_ACT"]:
            msg += (f"  first ACT {row['first_ACT']} "
                    f"({row['days_before_index_case']} days before the index case)")
        elif row["first_WATCH"]:
            msg += f"  first WATCH {row['first_WATCH']}, never reached ACT"
        else:
            msg += "  never fired"
        print(msg)

    if not all_scored:
        print("\nno county could be scored")
        return
    scored = pd.concat(all_scored, ignore_index=True)
    scored.to_csv(os.path.join(OUT, "replay_rvf_2018_predictions.csv"), index=False)
    out = {"rules_sha256": rules_hash, "commit": commit,
           "baseline_years": [min(BASELINE_YEARS), max(BASELINE_YEARS)],
           "habitat": "static only, no observed flood extent",
           "counties": summary}
    with open(os.path.join(OUT, "replay_rvf_2018_summary.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    print("\n" + json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
