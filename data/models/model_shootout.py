"""Compare model families for A1 and A2 on the same folds, honestly.

Why this exists: "we used logistic regression" is only defensible if the alternatives
were actually tried. This runs logistic regression, XGBoost, LightGBM, CatBoost, a
random forest and a soft-vote ensemble through the identical leave-one-season-out
procedure, with calibration fitted inside each fold on a held-back inner season.

What is being judged, and in what order:

  Brier skill   does the probability mean what it says, against the "normal for this
                week" baseline? This decides the alert, so it comes first.
  PR-AUC        for rare events, how good is the precision/recall trade-off?
  ROC-AUC       pure ranking. Flattering and least decision-relevant of the three.
  cal gap       |mean predicted - observed rate|. Large means the model is biased.

Training seasons only. The sealed holdout is not touched.

Usage: python model_shootout.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import json
import os
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

import seasons as S
import train as T

warnings.filterwarnings("ignore")
ARTIFACTS = os.path.join(os.path.dirname(__file__), "artifacts")


def fit_logistic(X, y, feats):
    med = X.median()
    scaler = StandardScaler().fit(X.fillna(med))
    model = LogisticRegression(max_iter=3000, C=1.0).fit(scaler.transform(X.fillna(med)), y)
    return lambda D: model.predict_proba(scaler.transform(D[feats].astype(float).fillna(med)))[:, 1]


def fit_xgb(X, y, feats):
    from xgboost import XGBClassifier
    m = XGBClassifier(
        n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
        colsample_bytree=0.8, reg_lambda=2.0, min_child_weight=20,
        eval_metric="logloss", tree_method="hist", n_jobs=4, random_state=0,
    ).fit(X, y)
    return lambda D: m.predict_proba(D[feats].astype(float))[:, 1]


def fit_lgbm(X, y, feats):
    from lightgbm import LGBMClassifier
    m = LGBMClassifier(
        n_estimators=300, num_leaves=15, learning_rate=0.05, subsample=0.8,
        colsample_bytree=0.8, reg_lambda=2.0, min_child_samples=50,
        n_jobs=4, random_state=0, verbose=-1,
    ).fit(X, y)
    return lambda D: m.predict_proba(D[feats].astype(float))[:, 1]


def fit_catboost(X, y, feats):
    from catboost import CatBoostClassifier
    m = CatBoostClassifier(
        iterations=300, depth=4, learning_rate=0.05, l2_leaf_reg=5.0,
        verbose=0, allow_writing_files=False, random_seed=0,
    ).fit(X.fillna(X.median()), y)
    med = X.median()
    return lambda D: m.predict_proba(D[feats].astype(float).fillna(med))[:, 1]


def fit_forest(X, y, feats):
    med = X.median()
    m = RandomForestClassifier(
        n_estimators=300, max_depth=8, min_samples_leaf=50,
        n_jobs=4, random_state=0,
    ).fit(X.fillna(med), y)
    return lambda D: m.predict_proba(D[feats].astype(float).fillna(med))[:, 1]


def fit_ensemble(X, y, feats):
    """Soft vote: the mean probability of the logistic model and the three boosters."""
    parts = [fit_logistic(X, y, feats), fit_xgb(X, y, feats),
             fit_lgbm(X, y, feats), fit_catboost(X, y, feats)]
    return lambda D: np.mean([p(D) for p in parts], axis=0)


FAMILIES = {
    "logistic (in use)": fit_logistic,
    "XGBoost": fit_xgb,
    "LightGBM": fit_lgbm,
    "CatBoost": fit_catboost,
    "random forest": fit_forest,
    "ensemble (vote of 4)": fit_ensemble,
}


def loso(df: pd.DataFrame, target: str, feats: list[str], fitter) -> pd.DataFrame:
    """Identical fold structure to train.leave_one_season_out, any model family."""
    train = S.open_split(df, "train", "train").dropna(subset=[target])
    out = []
    for block in sorted(train.season_block.unique()):
        tr = train[train.season_block != block]
        te = train[train.season_block == block]
        if len(tr) < 500 or te.empty or tr[target].nunique() < 2:
            continue
        inner = sorted(tr.season_block.unique())
        core, cal = tr[tr.season_block != inner[-1]], tr[tr.season_block == inner[-1]]
        if core[target].nunique() < 2 or cal[target].nunique() < 2:
            core, cal = tr, tr

        predict = fitter(core[feats].astype(float), core[target].astype(int), feats)
        iso = IsotonicRegression(out_of_bounds="clip").fit(
            predict(cal), cal[target].astype(int)
        )
        te = te.copy()
        te["p_cal"] = iso.predict(predict(te))
        out.append(te)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def score(p: pd.DataFrame, target: str, baseline: str) -> dict:
    y = p[target].astype(int)
    pc = p["p_cal"].clip(0, 1)
    ref = brier_score_loss(y, p[baseline].clip(0, 1))
    return {
        "brier_skill": round(1 - brier_score_loss(y, pc) / ref, 4),
        "pr_auc": round(average_precision_score(y, pc), 4),
        "roc_auc": round(roc_auc_score(y, pc), 4),
        "cal_gap": round(abs(pc.mean() - y.mean()), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    a = ap.parse_args()

    df = T.build_table(a.county)
    results = {}
    for code, target in T.TARGETS.items():
        feats = [f for f in T.features_for(code) if f in df.columns]
        baseline = "clim_dry_window" if code == "A1" else "clim_heavy_rain"
        print(f"\n=== {code}  {target}   ({len(feats)} features) ===")
        print(f"{'model':24} {'BrierSS':>9} {'PR-AUC':>8} {'ROC-AUC':>8} {'cal gap':>8}")
        results[code] = {}
        for name, fitter in FAMILIES.items():
            try:
                p = loso(df, target, feats, fitter)
                s = score(p, target, baseline)
            except Exception as exc:
                print(f"{name:24} FAILED {type(exc).__name__}: {exc}")
                continue
            results[code][name] = s
            print(f"{name:24} {s['brier_skill']:>+9.4f} {s['pr_auc']:>8.3f} "
                  f"{s['roc_auc']:>8.3f} {s['cal_gap']:>8.3f}")
        best = max(results[code], key=lambda k: results[code][k]["brier_skill"])
        print(f"  best Brier skill: {best}")

    os.makedirs(ARTIFACTS, exist_ok=True)
    path = os.path.join(ARTIFACTS, f"model_shootout_{a.county}.json")
    with open(path, "w") as fh:
        json.dump({"county": a.county, "note": "training seasons only, holdout untouched",
                   "results": results}, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
