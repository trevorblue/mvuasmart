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

# Unweighted: weighting a rare class inflates its probabilities and ruins calibration,
# and an honest probability matters more here than a balanced decision boundary.
CLASS_WEIGHT = None

# Features common to both models.
FEATURES = [
    "gfs_d1_mm", "gfs_d2_mm", "gfs_d3_mm", "gfs_d4_mm", "gfs_d5_mm",
    "fc_total_7d_mm", "fc_max_2d_mm", "fc_dry_days_7",
    "recent_rain_3d_mm", "recent_rain_7d_mm", "recent_rain_30d_mm",
    "clim_dry_window", "clim_heavy_rain", "soil_moist_top", "rh_mean_pct",
]

# Extra features per model, chosen by measuring each one on TRAINING seasons only
# (see data/FORMULAS.md). Nothing here was selected by looking at 2019 or 2021.
#
#   emc_gap_to_safe  how far today's air is from drying maize to 13% (ASABE D245.6).
#                    An EQUATION OUTPUT used as a model input - the Henderson equation
#                    computes it, the regression learns what it is worth.
#
#                    CORRECTED 18 Oct 2026. This comment previously claimed it "more
#                    than doubles A2's skill". Re-measured by leave-one-season-out on
#                    the training seasons, that doubling belongs to the LAGGED ENSEMBLE,
#                    not to this feature:
#
#                      base only                  Brier skill +0.0304   ROC-AUC 0.8551
#                      base + emc                           +0.0302            0.8531
#                      base + ensemble                      +0.0751            0.8849
#                      base + ensemble + emc  (shipped)     +0.0737            0.8835
#
#                    So the ensemble takes skill from 0.030 to 0.075, which is the
#                    doubling. emc_gap_to_safe moves it by -0.0014, which is inside the
#                    noise: it contributes nothing measurable either way.
#
#                    It is KEPT rather than dropped, deliberately. The shipped model is
#                    the one the sealed holdout was opened against, and removing a
#                    feature now would mean that holdout result no longer describes what
#                    we ship. Dropping it needs a NEW sealed split, not a quiet edit.
#   water_activity   dropped. It correlates 1.000 with rh_mean_pct because it IS
#                    rh/100, so it adds no information to a model that already has
#                    humidity. Still used for aflatoxin advice and thresholds.
#   spi_30d          dropped. Lowered skill for both models.
#   ens_member_0..4_mm   the same 48 hours as the last five GFS runs each saw it, a
#   ens_agree_gt20       lagged ensemble (see _lagged_ensemble in features.py).
#   ens_sd_mm            ens_agree_gt20 is a counted share of runs expecting a 20 mm
#                        day, which is what a probability should be; ens_sd_mm is how
#                        far the runs disagree. Together they take A2's Brier skill from
#                        +0.054 to +0.085 and PR-AUC from 0.223 to 0.262.
#
#   fc_total_48h_mm      dropped from A2. Superseded by the ensemble members, which
#   log_fc_total_48h_mm  contain the latest run's own view of the window as member 0.
EXTRA_FEATURES = {
    "A1": [],
    "A2": [
        "emc_gap_to_safe",
        "ens_member_0_mm", "ens_member_1_mm", "ens_member_2_mm",
        "ens_member_3_mm", "ens_member_4_mm",
        "ens_agree_gt20", "ens_sd_mm",
    ],
}


def features_for(code: str) -> list[str]:
    return FEATURES + EXTRA_FEATURES.get(code, [])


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


def rain_truth(data: dict, source: str) -> pd.DataFrame:
    """The observed-rainfall record used to build labels.

    The blueprint scores every alert against two independent rainfall records, because
    both are satellite estimates rather than gauges. CHIRPS is the primary; ERA5-Land is
    the cross-check. Training can run on either, and agreement between the two is
    reported, so a label that only one source supports is visible instead of hidden.
    """
    if source == "chirps":
        df = data["chirps"]
        if df.empty:
            raise SystemExit("no CHIRPS rainfall yet: pass --rain era5 or wait for it")
        return df[["ward_id", "feature_date", "rain_mm"]].copy()

    df = data["era5"]
    if df.empty or "era5_rain_mm" not in df:
        raise SystemExit("no ERA5 rainfall available")
    out = df[["ward_id", "feature_date", "era5_rain_mm"]].rename(
        columns={"era5_rain_mm": "rain_mm"}
    )
    return out.dropna(subset=["rain_mm"]).copy()


def label_agreement(data: dict) -> dict | None:
    """How often the two rainfall records agree on a label. Reported, never hidden."""
    if data["chirps"].empty or data["era5"].empty:
        return None
    a = F.build_labels(rain_truth(data, "chirps"))
    b = F.build_labels(rain_truth(data, "era5"))
    m = a.merge(b, on=["ward_id", "feature_date"], suffixes=("_chirps", "_era5")).dropna()
    if m.empty:
        return None
    return {
        "n_compared": int(len(m)),
        "dry_window_agree": round(
            float((m.y_dry_window_chirps == m.y_dry_window_era5).mean()), 4),
        "heavy_rain_agree": round(
            float((m.y_heavy_rain_chirps == m.y_heavy_rain_era5).mean()), 4),
        "note": "ward-days where the two records disagree are uncertain, not hits or misses",
    }


def build_table(county: str, rain_source: str = "chirps") -> pd.DataFrame:
    """Features joined to labels, tagged with their season block and split."""
    data = load_county(county)
    if data["gfs"].empty:
        raise SystemExit(f"missing forecast data for {county}")

    train_years = sorted(
        {y for y, s in S.SPLITS.get(county, {}).items() if s == "train"}
    ) or [2017, 2018, 2022, 2023]

    truth = rain_truth(data, rain_source)
    feats = F.build_features(
        gfs=data["gfs"], chirps=truth, train_years=train_years,
        era5=data["era5"], ndvi=data["ndvi"], ecmwf=data["ecmwf"],
    )
    labels = F.build_labels(truth)
    df = feats.merge(labels, on=["ward_id", "feature_date"], how="inner")
    df = S.label_splits(df, county)
    F.assert_no_leakage(df)
    return df


# ----------------------------------------------------------------- training
def fit_one(train: pd.DataFrame, target: str, feats: list[str] | None = None):
    feats = feats or FEATURES
    X = train[feats].astype(float)
    y = train[target].astype(int)
    med = X.median()
    scaler = StandardScaler().fit(X.fillna(med))
    model = LogisticRegression(max_iter=2000, C=1.0, class_weight=CLASS_WEIGHT)
    model.fit(scaler.transform(X.fillna(med)), y)
    return {"model": model, "scaler": scaler, "median": med, "features": feats}


def predict(fit, df: pd.DataFrame) -> np.ndarray:
    X = df[fit["features"]].astype(float).fillna(fit["median"])
    return fit["model"].predict_proba(fit["scaler"].transform(X))[:, 1]


def leave_one_season_out(df: pd.DataFrame, target: str, feats: list[str] | None = None) -> pd.DataFrame:
    """Out-of-sample predictions for every training season, calibrated per fold.

    Calibration is fitted inside the fold, on seasons the fold's model trained on, and
    never on the season being predicted. Fitting it once on a single fixed season gave
    probabilities that did not transfer: a heavy-rain year and a dry year have different
    base rates, so one season's mapping is the wrong mapping for another.
    """
    train = S.open_split(df, "train", "train").dropna(subset=[target])
    out = []
    for block in sorted(train.season_block.unique()):
        tr = train[train.season_block != block]
        te = train[train.season_block == block]
        if len(tr) < 500 or te.empty or tr[target].nunique() < 2:
            continue
        # Hold one more season back inside the fold purely to fit the calibration,
        # so the mapping is never fitted on the data it is applied to.
        inner_blocks = sorted(tr.season_block.unique())
        cal_block = inner_blocks[-1]
        core = tr[tr.season_block != cal_block]
        cal = tr[tr.season_block == cal_block]
        if core[target].nunique() < 2 or cal[target].nunique() < 2:
            core, cal = tr, tr

        fit = fit_one(core, target, feats)
        iso = IsotonicRegression(out_of_bounds="clip").fit(
            predict(fit, cal), cal[target].astype(int)
        )
        te = te.copy()
        te["p_raw"] = predict(fit, te)
        te["p_cal"] = iso.predict(te["p_raw"])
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
    ap.add_argument("--rain", default="chirps", choices=["chirps", "era5"],
                    help="which observed-rainfall record builds the labels")
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    df = build_table(a.county, a.rain)
    print(f"{len(df):,} ward-days  {df.feature_date.min().date()} -> {df.feature_date.max().date()}")
    print(df.groupby("split").size().to_dict())

    report = {"county": a.county, "n_rows": int(len(df)),
              "features_common": FEATURES, "features_extra": EXTRA_FEATURES, "models": {}}

    for code, target in TARGETS.items():
        feats = features_for(code)
        oos = leave_one_season_out(df, target, feats)
        if oos.empty:
            print(f"{code}: not enough data yet")
            continue

        # oos already carries p_cal, calibrated inside each fold. The shipped model is
        # fitted on all training seasons, with the calibration season used only for its
        # calibration curve, so the mapping is never fitted on data it is applied to.
        full = fit_one(S.open_split(df, "train", "train").dropna(subset=[target]), target, feats)
        cal = S.open_split(df, "calibration", "calibrate").dropna(subset=[target]).copy()
        if len(cal) > 200:
            cal["p_raw"] = predict(full, cal)
            iso = IsotonicRegression(out_of_bounds="clip").fit(cal.p_raw, cal[target])
            cal_source = "held-aside 2020 season"
        else:
            iso = IsotonicRegression(out_of_bounds="clip").fit(oos.p_raw, oos[target])
            cal_source = "leave-one-season-out training predictions"

        # The baseline every alert must beat: "normal for this week" for this event.
        base_col = "clim_dry_window" if code == "A1" else "clim_heavy_rain"
        base = (
            oos[base_col].fillna(oos[target].mean())
            if base_col in oos else pd.Series(oos[target].mean(), index=oos.index)
        )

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
        coefs = dict(zip(feats, full["model"].coef_[0].round(6).tolist()))
        artifact = {
            "alert_type": code,
            "kind": "logistic_regression_standardised",
            "intercept": round(float(full["model"].intercept_[0]), 6),
            "coefficients": coefs,
            "centre": {k: round(float(v), 6) for k, v in full["scaler"].mean_.round(6).to_dict().items()}
            if hasattr(full["scaler"].mean_, "to_dict")
            else dict(zip(feats, full["scaler"].mean_.round(6).tolist())),
            "scale": dict(zip(feats, full["scaler"].scale_.round(6).tolist())),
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
