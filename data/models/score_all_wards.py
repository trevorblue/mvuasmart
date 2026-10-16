"""Produce real, model-scored rows for every ward, ready to load into Oracle.

Why this exists
---------------
A check of NgaoDB on 15 October 2026 found the dashboard running on:

  * `model_version = heuristic-v0.1-replay` and `heuristic-v0-demo` — no trained model
  * `confidence_pct` unrelated to risk: ward 27017 had probability 0 and confidence 84,
    and the confidence range is 55-84 whether the decision is NONE or ACT
  * 90 alerts back-dated to October and November 2006, `approved_by = REPLAY_DEMO`,
    status SENT
  * six alert types only, with B1 mislabelled "Rift Valley fever risk"

This script replaces the first two with real output. For every ward it writes the
calibrated probability from the trained models and the rules, in the shape
`risk_scores` already uses, so the dashboard needs no schema change.

The confidence column
---------------------
`confidence_pct` is written as **NULL**, deliberately, except where a genuine measure
exists. There is no honest way to turn a single calibrated probability into a separate
confidence number: the probability already *is* the uncertainty. A second number next to
it can only be decoration.

Where a real measure does exist it is written instead, and `confidence_basis` says which:

  A2  the share of the last five GFS runs that expect a 20 mm day (`ens_agree_gt20`).
      That is a counted frequency of model agreement, which is what "confidence" should
      mean. Five runs agreeing is genuinely more trustworthy than one.
  B4  the blend weight chosen for that county, which says how much of the forecast is
      model and how much is persistence.

Everything else gets NULL and `confidence_basis = 'none: probability is the uncertainty'`.

What is real and what is not
----------------------------
  A1, A2        trained logistic models, calibrated, leave-one-season-out validated.
                Uasin Gishu only: the herder counties have no forecast training data.
  B4            trained drought forecast, validated against climatology AND persistence
                in all five counties and in both El Nino and La Nina years.
  A3            Henderson equation, published constants, no training needed.
  A4, B2        rule whose ward ranking is validated on three held-out floods.
  B1            GloFAS rule, never tested against a flood. Marked unvalidated.
  B3            two-stage rule. Stage 2 cannot fire without livestock reports, so every
                row is WATCH at most. Marked unvalidated, with the 2018 result recorded.
  C1            county-level conditions index, not calibrated to cases.
  A5            allocation, not a risk score, so it is not in this file.

Usage:
    python score_all_wards.py --as-of 2026-10-15
"""
from __future__ import annotations

import argparse
import glob
import os
from datetime import date

import numpy as np
import pandas as pd

ART = os.path.join(os.path.dirname(__file__), "artifacts")
RAW = os.path.join(os.path.dirname(__file__), "..", "raw_exports")
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "db", "load")

FARMER_COUNTY = "uasin_gishu"
HERDER_COUNTIES = ["garissa", "wajir", "mandera", "tana_river", "kilifi"]

# Validation status, carried into the database so a dashboard can show it.
VALIDATION = {
    "A1": "validated: ROC-AUC 0.948, Brier skill +0.109, leave-one-season-out",
    "A2": "validated: ROC-AUC 0.867, Brier skill +0.085, catches 52% at 0.15",
    "A3": "equation validated against published ASABE D245.6 tables",
    "A4": "ward ranking validated on 3 held-out floods (2007, 2011, 2015)",
    "B1": "UNVALIDATED: GloFAS rule, never tested against an observed flood",
    "B2": "ward ranking validated on 3 held-out floods; sub-daily rain not available",
    "B3": "UNVALIDATED: failed the 2018 Wajir test, 1 day of warning. Stage 2 needs livestock reports",
    "B4": "validated: beats climatology and persistence in 5 counties, both ENSO phases",
    "C1": "UNCALIBRATED conditions index, county level only",
}


def decide(p: pd.Series, act: float, watch: float) -> pd.Series:
    return pd.Series(
        np.where(p >= act, "ACT", np.where(p >= watch, "WATCH", "NONE")), index=p.index
    )


def score_farmer(as_of: pd.Timestamp) -> pd.DataFrame:
    """A1 and A2 from the trained models, on the latest available feature row."""
    import train as T

    rows = []
    df = T.build_table(FARMER_COUNTY)
    df["feature_date"] = pd.to_datetime(df["feature_date"])
    latest = df[df.feature_date <= as_of].groupby("ward_id", as_index=False).tail(1)
    if latest.empty:
        return pd.DataFrame()

    for code, target in T.TARGETS.items():
        feats = [f for f in T.features_for(code) if f in df.columns]
        train = df[df.split == "train"].dropna(subset=[target])
        if train.empty or train[target].nunique() < 2:
            continue
        fit = T.fit_one(train, target, feats)
        from sklearn.isotonic import IsotonicRegression
        cal = df[df.split == "calibration"].dropna(subset=[target])
        p_raw = T.predict(fit, latest)
        if not cal.empty and cal[target].nunique() > 1:
            iso = IsotonicRegression(out_of_bounds="clip").fit(
                T.predict(fit, cal), cal[target].astype(int))
            p = iso.predict(p_raw)
        else:
            p = p_raw

        act = 0.69 if code == "A1" else 0.15
        out = pd.DataFrame({
            "ward_id": latest.ward_id.values,
            "score_date": as_of.date().isoformat(),
            "alert_type": code,
            "raw_score": np.round(p_raw, 4),
            "probability": np.round(p, 4),
            "decision": decide(pd.Series(p), act, act * 0.6).values,
            "model_version": "ngao-logistic-2026.10",
        })
        if code == "A2" and "ens_agree_gt20" in latest:
            out["confidence_pct"] = (latest.ens_agree_gt20.values * 100).round(0)
            out["confidence_basis"] = "share of the last 5 GFS runs expecting a 20mm day"
        else:
            out["confidence_pct"] = np.nan
            out["confidence_basis"] = "none: probability is the uncertainty"
        rows.append(out)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_drought(as_of: pd.Timestamp) -> pd.DataFrame:
    """B4: latest observed status plus the 48-day forecast, per ward, per county."""
    import drought_forecast as DF
    from drought_status import calculate_drought_status, load_county_ndvi, load_veg_fraction

    rows = []
    for county in [FARMER_COUNTY] + HERDER_COUNTIES:
        try:
            status = calculate_drought_status(
                load_county_ndvi(county), as_of.date(),
                veg_fraction=load_veg_fraction(county))
        except Exception as exc:
            print(f"  {county}: drought status unavailable ({type(exc).__name__})")
            continue
        try:
            panel = DF.build_panel(county)
            preds = DF.leave_one_year_out(panel)
            latest = preds.sort_values("issue_date").groupby("ward_id", as_index=False).tail(1)
            w = float(latest.blend_w.mean()) if "blend_w" in latest else 1.0
        except Exception as exc:
            print(f"  {county}: drought forecast unavailable ({type(exc).__name__})")
            latest, w = pd.DataFrame(), 1.0

        if not latest.empty:
            out = pd.DataFrame({
                "ward_id": latest.ward_id.values,
                "score_date": as_of.date().isoformat(),
                "alert_type": "B4",
                "raw_score": latest.p_model.round(4).values if "p_model" in latest
                             else latest.p_cal.round(4).values,
                "probability": latest.p_cal.round(4).values,
                "decision": decide(latest.p_cal, 0.60, 0.35).values,
                "model_version": "ngao-drought-48d-2026.10",
                "confidence_pct": round(w * 100),
                "confidence_basis": f"blend weight: {w:.0%} model, {1-w:.0%} persistence",
            })
            rows.append(out)

        obs = status.dropna(subset=["vci3m"])
        if not obs.empty:
            rows.append(pd.DataFrame({
                "ward_id": obs.ward_id.values,
                "score_date": as_of.date().isoformat(),
                "alert_type": "B4_OBS",
                "raw_score": obs.vci3m.values,
                "probability": np.nan,
                "decision": np.where(obs.vci3m < 35, "WATCH", "NONE"),
                "model_version": "ngao-vci3m-observed-2026.10",
                "confidence_pct": np.nan,
                "confidence_basis": "observed index, not a forecast",
            }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_rules(as_of: pd.Timestamp) -> pd.DataFrame:
    """A3, A4, B2 from the rules, over whatever counties have the inputs."""
    import rules as R
    import train as T

    rows = []
    try:
        df = T.build_table(FARMER_COUNTY)
        df["feature_date"] = pd.to_datetime(df["feature_date"])
        latest = df[df.feature_date <= as_of].groupby("ward_id", as_index=False).tail(1)
        static = pd.read_csv(os.path.join(RAW, FARMER_COUNTY,
                                          f"ngao_static_{FARMER_COUNTY}.csv"))
        for code, cropland in (("A4", True), ("B2", False)):
            fl = R.flood_risk(latest, static, cropland_only=cropland)
            rows.append(pd.DataFrame({
                "ward_id": fl.ward_id.values,
                "score_date": as_of.date().isoformat(),
                "alert_type": code,
                "raw_score": fl.probability.values,
                "probability": fl.probability.values,
                "decision": fl.decision.values,
                "model_version": "ngao-flood-rule-2026.10",
                "confidence_pct": np.nan,
                "confidence_basis": "none: rule, not a calibrated model",
            }))
        af = R.aflatoxin_risk(latest)
        if not af.empty:
            rows.append(pd.DataFrame({
                "ward_id": af.ward_id.values,
                "score_date": as_of.date().isoformat(),
                "alert_type": "A3",
                "raw_score": af.probability.values,
                "probability": af.probability.values,
                "decision": af.decision.values,
                "model_version": "ngao-aflatoxin-henderson-2026.10",
                "confidence_pct": np.nan,
                "confidence_basis": "none: published equation, not a calibrated model",
            }))
    except Exception as exc:
        print(f"  rules unavailable: {type(exc).__name__}: {exc}")
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=date.today().isoformat())
    a = ap.parse_args()
    as_of = pd.Timestamp(a.as_of)
    os.makedirs(OUT, exist_ok=True)

    print(f"scoring every ward as of {as_of.date()}\n")
    parts = []
    print("A1, A2 trained models:")
    parts.append(score_farmer(as_of))
    print("B4 drought forecast and observed status:")
    parts.append(score_drought(as_of))
    print("A3, A4, B2 rules:")
    parts.append(score_rules(as_of))

    scores = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    scores["is_replay"] = "N"
    scores["is_demo"] = "N"
    scores["validation"] = scores.alert_type.str.replace("_OBS", "", regex=False).map(
        VALIDATION).fillna("see data/models/artifacts")

    path = os.path.join(OUT, f"risk_scores_{as_of.date().isoformat()}.csv")
    scores.to_csv(path, index=False)

    print()
    print(scores.groupby(["alert_type", "decision"]).size().to_string())
    print()
    print(f"{len(scores):,} rows, {scores.ward_id.nunique()} wards, "
          f"{scores.alert_type.nunique()} alert types -> {path}")
    real = scores.confidence_pct.notna().sum()
    print(f"confidence_pct: {real:,} rows carry a real measured value, "
          f"{len(scores) - real:,} are NULL by design")


if __name__ == "__main__":
    main()
