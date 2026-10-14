"""Train, calibrate and score the A1 (dry window) and A2 (heavy rain) models.

Design decisions, all from the blueprint:

* Split by season, never at random: daily rows are correlated, so a random split leaks.
  Leave-one-season-out over the training blocks; 2019 and 2021 stay sealed.
* Calibrate on a season the model never trained on, so "70% sure" means 70%.
* Abstain rather than guess: when GFS and ECMWF disagree, or inputs are missing, the
  ward goes on the officers' Watch list instead of sending an SMS.
* Ship as coefficients. The model is exported as a logistic-regression equation plus a
  calibration lookup table, so scoring is plain SQL inside Autonomous Database. No
  Python server, no OML4Py dependency, nothing to go wrong on stage.

Usage: python train.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

import features as F
import seasons as S

RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
OUT = os.path.join(os.path.dirname(__file__), "artifacts")

TARGETS = {"A1": "y_dry_window", "A2": "y_heavy_rain"}

FEATURES = [
    "gfs_d1_mm", "gfs_d2_mm", "gfs_d3_mm", "gfs_d4_mm", "gfs_d5_mm",
    "fc_total_7d_mm", "fc_max_2d_mm", "fc_dry_days_7",
    "recent_rain_3d_mm", "recent_rain_7d_mm", "recent_rain_30d_mm",
    "clim_dry_window", "soil_moist_top", "rh_mean_pct",
]


# ------------------------------------------------------------------ loading
def load_county(county: str) -> dict[str, pd.DataFrame]:
    d = os.path.join(RAW, county)

    def read(pattern, date_cols=("feature_date",)):
        files = sorted(glob.glob(os.path.join(d, pattern)))
        if not files:
            return pd.DataFrame()
        df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
        for c in date_cols:
            if c in df:
                df[c] = pd.to_datetime(df[c])
        return df

    return {
        "gfs": read("ngao_gfs_*.csv"),
        "ecmwf": read("ngao_ecmwf_*.csv"),
        "ndvi": read("ngao_ndvi_*.csv"),
        "chirps": read("raw_chirps_daily_*.csv"),
        "era5": read("era5_land_daily.csv"),
    }


def build_table(county: str) -> pd.DataFrame:
    """Features joined to labels, tagged with their season block and split."""
    data = load_county(county)
    if data["gfs"].empty or data["chirps"].empty:
        raise SystemExit(f"missing forecast or rain data for {county}")

    train_years = sorted(
        {y for y, s in S.SPLITS.get(county, {}).items() if s == "train"}
    ) or [2017, 2018, 2022, 2023]

    feats = F.build_features(
        gfs=data["gfs"], chirps=data["chirps"], train_years=train_years,
        era5=data["era5"], ndvi=data["ndvi"], ecmwf=data["ecmwf"],
    )
    labels = F.build_labels(data["chirps"])
    df = feats.merge(labels, on=["ward_id", "feature_date"], how="inner")
    df = S.label_splits(df, county)
    F.assert_no_leakage(df)
    return df


# ----------------------------------------------------------------- training
def fit_one(train: pd.DataFrame, target: str):
    X = train[FEATURES].astype(float)
    y = train[target].astype(int)
    med = X.median()
    scaler = StandardScaler().fit(X.fillna(med))
    model = LogisticRegression(max_iter=2000, C=1.0, class_weight="balanced")
    model.fit(scaler.transform(X.fillna(med)), y)
    return {"model": model, "scaler": scaler, "median": med}


def predict(fit, df: pd.DataFrame) -> np.ndarray:
    X = df[FEATURES].astype(float).fillna(fit["median"])
    return fit["model"].predict_proba(fit["scaler"].transform(X))[:, 1]


def leave_one_season_out(df: pd.DataFrame, target: str) -> pd.DataFrame:
    """Out-of-sample predictions for every training season."""
    train = S.open_split(df, "train", "train").dropna(subset=[target])
    out = []
    for block in sorted(train.season_block.unique()):
        tr = train[train.season_block != block]
        te = train[train.season_block == block]
        if len(tr) < 500 or te.empty or tr[target].nunique() < 2:
            continue
        fit = fit_one(tr, target)
        te = te.copy()
        te["p_raw"] = predict(fit, te)
        out.append(te)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def skill(y, p, baseline) -> dict:
    """Brier skill against the 'normal for this week' guess, plus AUC."""
    bs = brier_score_loss(y, p)
    bs_ref = brier_score_loss(y, np.clip(baseline, 0, 1))
    return {
        "brier": round(bs, 4),
        "brier_climatology": round(bs_ref, 4),
        "brier_skill_score": round(1 - bs / bs_ref, 4) if bs_ref > 0 else None,
        "auc": round(roc_auc_score(y, p), 4) if len(np.unique(y)) > 1 else None,
        "base_rate": round(float(np.mean(y)), 4),
        "n": int(len(y)),
    }


def calibration_table(iso: IsotonicRegression, bins: int = 50) -> list[dict]:
    grid = np.linspace(0, 1, bins + 1)
    return [{"p_raw": round(float(g), 4), "p_cal": round(float(iso.predict([g])[0]), 4)}
            for g in grid]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    df = build_table(a.county)
    print(f"{len(df):,} ward-days  {df.feature_date.min().date()} -> {df.feature_date.max().date()}")
    print(df.groupby("split").size().to_dict())

    report = {"county": a.county, "n_rows": int(len(df)), "features": FEATURES, "models": {}}

    for code, target in TARGETS.items():
        oos = leave_one_season_out(df, target)
        if oos.empty:
            print(f"{code}: not enough data yet")
            continue

        # Calibrate on the held-aside calibration season; fall back to out-of-sample
        # training predictions if that season has no rows yet.
        cal = S.open_split(df, "calibration", "calibrate").dropna(subset=[target])
        full = fit_one(S.open_split(df, "train", "train").dropna(subset=[target]), target)
        if len(cal) > 200:
            cal = cal.copy()
            cal["p_raw"] = predict(full, cal)
            iso = IsotonicRegression(out_of_bounds="clip").fit(cal.p_raw, cal[target])
            cal_source = "2020 calibration season"
        else:
            iso = IsotonicRegression(out_of_bounds="clip").fit(oos.p_raw, oos[target])
            cal_source = "leave-one-season-out training predictions"

        oos["p_cal"] = iso.predict(oos.p_raw)
        base = oos.clim_dry_window.fillna(oos[target].mean()) if code == "A1" else \
            pd.Series(oos[target].mean(), index=oos.index)

        m = {
            "target": target,
            "calibrated_on": cal_source,
            "raw": skill(oos[target], oos.p_raw, base),
            "calibrated": skill(oos[target], oos.p_cal, base),
            "seasons_tested": sorted(int(b) for b in oos.season_block.unique()),
        }
        report["models"][code] = m
        print(f"{code} {target}: {m['calibrated']}")

        # Ship as an equation + lookup table so Autonomous Database can score in SQL.
        coefs = dict(zip(FEATURES, full["model"].coef_[0].round(6).tolist()))
        artifact = {
            "alert_type": code,
            "kind": "logistic_regression_standardised",
            "intercept": round(float(full["model"].intercept_[0]), 6),
            "coefficients": coefs,
            "centre": {k: round(float(v), 6) for k, v in full["scaler"].mean_.round(6).to_dict().items()}
            if hasattr(full["scaler"].mean_, "to_dict")
            else dict(zip(FEATURES, full["scaler"].mean_.round(6).tolist())),
            "scale": dict(zip(FEATURES, full["scaler"].scale_.round(6).tolist())),
            "median_fill": {k: (None if pd.isna(v) else round(float(v), 6))
                            for k, v in full["median"].items()},
            "calibration": calibration_table(iso),
        }
        with open(os.path.join(OUT, f"model_{code}_{a.county}.json"), "w") as fh:
            json.dump(artifact, fh, indent=2)

    with open(os.path.join(OUT, f"report_{a.county}.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    print(f"\nwrote artifacts to {OUT}")


if __name__ == "__main__":
    main()
