"""Open the sealed holdout, once, and score A1 and A2 on years they have never seen.

The protocol, enforced by seasons.py rather than by good intentions
------------------------------------------------------------------
1. Fit on the TRAIN split only.
2. Calibrate on the CALIBRATION split only (2020). `open_split` refuses any other use.
3. Predict on the HOLDOUT split WITHOUT reading its answers. The split is readable for
   'replay', which gives features; the labels are not touched at this point.
4. FREEZE those predictions. `freeze()` writes a manifest carrying the git commit and a
   SHA-256 of the prediction file.
5. Only now read the answers and score. `open_split(..., 'score')` raises SealedHoldout
   if no manifest exists, so the answers cannot be reached before the predictions are
   fixed.

Step 4 is what makes step 5 meaningful. Once the predictions are hashed, no amount of
subsequent tuning can change what was predicted, and `check_frozen()` will refuse a
rerun whose predictions differ.

What is being tested
--------------------
Uasin Gishu 2019 and 2021, reserved since the start of the project and never looked at.
2019 is an El Nino year (OND ONI +0.52) and 2021 is a La Nina year (-1.01), so this
gives one honest observation in each ocean phase.

Expect the holdout numbers to be LOWER than the training-season numbers. That is normal
and is the entire reason the holdout exists: leave-one-season-out still reuses the same
nine seasons, and any model flatters itself on data it has met. A large drop means
overfitting; a small drop means the model generalises.

This runs ONCE. Afterwards every modelling decision is contaminated by knowing the
answer, so nothing may be retuned on the strength of it.

Usage: python unseal_holdout.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

import seasons as S
import train as T

ART = os.path.join(os.path.dirname(__file__), "artifacts")


def score(y: pd.Series, p: pd.Series, baseline: pd.Series) -> dict:
    ref = brier_score_loss(y, baseline.clip(0, 1))
    return {
        "n": int(len(y)),
        "base_rate": round(float(y.mean()), 4),
        "brier": round(brier_score_loss(y, p.clip(0, 1)), 4),
        "brier_climatology": round(ref, 4),
        "brier_skill_score": round(1 - brier_score_loss(y, p.clip(0, 1)) / ref, 4) if ref else None,
        "roc_auc": round(roc_auc_score(y, p), 4) if y.nunique() > 1 else None,
        "pr_auc": round(average_precision_score(y, p), 4) if y.nunique() > 1 else None,
        "calibration_gap": round(abs(float(p.mean()) - float(y.mean())), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    # The first seal (2019 + 2021) was opened on 16 Oct 2026 and its files are kept as
    # the record. A new seal writes new files and its own manifest, and runs once.
    ap.add_argument("--seal", default=None)
    a = ap.parse_args()
    seal = a.seal or S.CURRENT_SEAL.get(a.county, f"holdout_{a.county}")
    if os.path.exists(os.path.join(S.MANIFEST_DIR, f"{seal}.json")):
        raise SystemExit(f"{seal} was already opened; a seal runs once. "
                         "Seal a new season to get a new unbiased estimate.")
    stem = seal if seal != f"holdout_{a.county}" else f"holdout_{a.county}"

    df = T.build_table(a.county)
    print(f"{a.county}: {len(df):,} ward-days")
    print(df.split.value_counts().to_dict(), "\n")

    train = S.open_split(df, "train", "train")
    calib = S.open_split(df, "calibration", "calibrate")
    # 'replay' gives the holdout FEATURES. The labels are not read until after freezing.
    hold = S.open_split(df, "holdout", "replay")
    print(f"train {len(train):,} | calibration {len(calib):,} | holdout {len(hold):,}")
    print(f"holdout seasons: {sorted(hold.season_block.unique())}\n")

    preds = hold[["ward_id", "feature_date", "season_block"]].copy()
    for code, target in T.TARGETS.items():
        feats = [f for f in T.features_for(code) if f in df.columns]
        tr = train.dropna(subset=[target])
        ca = calib.dropna(subset=[target])
        fit = T.fit_one(tr, target, feats)
        iso = IsotonicRegression(out_of_bounds="clip").fit(
            T.predict(fit, ca), ca[target].astype(int)
        )
        preds[f"p_{code}"] = iso.predict(T.predict(fit, hold))
        print(f"{code}: fitted on {len(tr):,} train rows, calibrated on {len(ca):,}")

    pred_path = os.path.join(ART, f"{stem}_predictions.csv")
    preds.to_csv(pred_path, index=False)

    commit = os.popen("git rev-parse --short HEAD").read().strip()
    manifest = S.freeze(seal, pred_path, commit, [])
    print(f"\npredictions frozen: {os.path.basename(manifest)} (commit {commit})")
    print("the answers can now be read, and not before\n")

    answers = S.open_split(df, "holdout", "score", seal=seal)
    merged = preds.merge(
        answers[["ward_id", "feature_date", "y_dry_window", "y_heavy_rain",
                 "clim_dry_window", "clim_heavy_rain"]],
        on=["ward_id", "feature_date"], how="inner",
    )

    out = {"county": a.county, "commit": commit,
           "holdout_seasons": sorted(int(x) for x in hold.season_block.unique()),
           "results": {}}
    print(f"{'':6}{'n':>8}{'base':>8}{'ROC-AUC':>10}{'PR-AUC':>9}{'BrierSS':>10}{'cal gap':>9}")
    for code, target, clim in (("A1", "y_dry_window", "clim_dry_window"),
                               ("A2", "y_heavy_rain", "clim_heavy_rain")):
        m = merged.dropna(subset=[target, clim])
        r = score(m[target].astype(int), m[f"p_{code}"], m[clim])
        out["results"][code] = r
        print(f"{code:6}{r['n']:>8,}{r['base_rate']:>8.3f}{r['roc_auc']:>10.4f}"
              f"{r['pr_auc']:>9.3f}{r['brier_skill_score']:>+10.4f}{r['calibration_gap']:>9.3f}")

        # Per season, because one bad year can hide inside an average.
        out["results"][code]["per_season"] = {}
        for blk, g in m.groupby("season_block"):
            gr = score(g[target].astype(int), g[f"p_{code}"], g[clim])
            out["results"][code]["per_season"][int(blk)] = gr
            print(f"   {int(blk)}{gr['n']:>9,}{gr['base_rate']:>8.3f}{gr['roc_auc']:>10.4f}"
                  f"{gr['pr_auc']:>9.3f}{gr['brier_skill_score']:>+10.4f}{gr['calibration_gap']:>9.3f}")

    out["seal"] = seal
    res_path = os.path.join(ART, f"{stem}_result.json")
    with open(res_path, "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"\nwrote {res_path}")


if __name__ == "__main__":
    main()
