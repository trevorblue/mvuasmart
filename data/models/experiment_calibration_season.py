"""Does calibrating A2 on one season transfer to a season with a different base rate?

Why this was run
----------------
The second sealed holdout (2026 short rains, opened 22 Dec 2026) failed for A2:
Brier skill -0.702, which is worse than climatology, with a calibration gap of 0.079.
The diagnosis was not a broken model but a broken *mapping*. In 2026 heavy rain fell on
1.9% of ward-days, the lowest of any season on record, while the shipped model predicted
9.8% on average.

`train.py` fits the shipped isotonic calibration on the single calibration season, 2020,
whose observed heavy-rain rate was 8.3% - the second wettest of ten seasons. A mapping
learned on a wet year carries that year's base rate into every year it is applied to.

`leave_one_season_out()` already avoids this: inside each fold it holds back an inner
season and fits the calibration there, and its docstring says why - "a heavy-rain year
and a dry year have different base rates, so one season's mapping is the wrong mapping
for another". The shipped path did not follow its own advice, and the fallback branch
that pools out-of-fold predictions only ran when the calibration season was too small.

What this measures
------------------
Three ways of fitting the calibration, each scored by nested leave-one-season-out on
TRAINING SEASONS ONLY. The 2026 holdout is not read here, and nothing is tuned on it.

  single_2020  isotonic fitted on the 2020 season          (what ships today)
  inner_season isotonic fitted on one inner season per fold (what LOSO does internally)
  pooled_oof   isotonic fitted on the out-of-fold predictions of every other season

For each fold the test season is excluded from fitting the model AND from fitting the
calibration, so no number here is scored on data its own mapping saw.

Usage: python experiment_calibration_season.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

import seasons as S
import train as T

ART = os.path.join(os.path.dirname(__file__), "artifacts")


def oof_predictions(df: pd.DataFrame, target: str, feats: list[str],
                    seasons: list[int]) -> pd.DataFrame:
    """Raw (uncalibrated) out-of-fold predictions for each season in `seasons`."""
    out = []
    for block in seasons:
        tr = df[(df.season_block != block) & df.season_block.isin(seasons)]
        te = df[df.season_block == block]
        if len(tr) < 500 or te.empty or tr[target].nunique() < 2:
            continue
        fit = T.fit_one(tr.dropna(subset=[target]), target, feats)
        te = te.copy()
        te["p_raw"] = T.predict(fit, te)
        out.append(te)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    a = ap.parse_args()

    df = T.build_table(a.county)
    df["feature_date"] = pd.to_datetime(df["feature_date"])
    train = S.open_split(df, "train", "train")
    calib = S.open_split(df, "calibration", "calibrate")
    seasons = sorted(int(b) for b in train.season_block.unique())
    print(f"{a.county}: training seasons {seasons}, calibration season "
          f"{sorted(int(b) for b in calib.season_block.unique())}")
    print("the sealed 2026 season is NOT read here\n")

    report = {"county": a.county, "train_seasons": seasons, "models": {}}
    for code, target in T.TARGETS.items():
        feats = [f for f in T.features_for(code) if f in df.columns]
        base = train.dropna(subset=[target])
        oof = oof_predictions(base, target, feats, seasons)
        if oof.empty:
            continue
        # One raw model per fold is reused by all three calibration methods, so the only
        # thing that differs between the rows below is how p_raw becomes a probability.
        ca = calib.dropna(subset=[target])
        clim_col = "clim_dry_window" if code == "A1" else "clim_heavy_rain"

        rows = {}
        for method in ("single_2020", "inner_season", "pooled_oof"):
            per_season, preds, truth, clim = {}, [], [], []
            for block in seasons:
                te = oof[oof.season_block == block]
                if te.empty:
                    continue
                if method == "single_2020":
                    fit = T.fit_one(base[base.season_block != block], target, feats)
                    iso = IsotonicRegression(out_of_bounds="clip").fit(
                        T.predict(fit, ca), ca[target].astype(int))
                elif method == "inner_season":
                    inner = [s for s in seasons if s != block][-1]
                    src = oof[oof.season_block == inner]
                    iso = IsotonicRegression(out_of_bounds="clip").fit(
                        src.p_raw, src[target].astype(int))
                else:
                    src = oof[oof.season_block != block]
                    iso = IsotonicRegression(out_of_bounds="clip").fit(
                        src.p_raw, src[target].astype(int))
                p = iso.predict(te.p_raw)
                y = te[target].astype(int)
                ref = brier_score_loss(y, te[clim_col].fillna(y.mean()).clip(0, 1))
                per_season[block] = {
                    "n": int(len(y)),
                    "base_rate": round(float(y.mean()), 4),
                    "predicted_mean": round(float(np.mean(p)), 4),
                    "calibration_gap": round(abs(float(np.mean(p)) - float(y.mean())), 4),
                    "brier_skill_score": round(1 - brier_score_loss(y, p) / ref, 4) if ref else None,
                }
                preds.append(p); truth.append(y.values); clim.append(te[clim_col].fillna(y.mean()).values)
            p = np.concatenate(preds); y = np.concatenate(truth); c = np.clip(np.concatenate(clim), 0, 1)
            ref = brier_score_loss(y, c)
            rows[method] = {
                "overall": {
                    "n": int(len(y)),
                    "base_rate": round(float(y.mean()), 4),
                    "predicted_mean": round(float(p.mean()), 4),
                    "calibration_gap": round(abs(float(p.mean()) - float(y.mean())), 4),
                    "roc_auc": round(roc_auc_score(y, p), 4),
                    "brier_skill_score": round(1 - brier_score_loss(y, p) / ref, 4) if ref else None,
                    # The spread of the per-season gap is the number that matters: a
                    # mapping that transfers has a small gap in wet AND dry seasons.
                    "worst_season_gap": round(max(v["calibration_gap"] for v in per_season.values()), 4),
                    "worst_season_skill": round(min(v["brier_skill_score"] for v in per_season.values()), 4),
                },
                "per_season": per_season,
            }
        report["models"][code] = rows

        print(f"== {code} ({target}), nested leave-one-season-out on training seasons")
        print(f"{'calibration fitted on':22}{'cal gap':>9}{'worst season gap':>18}"
              f"{'Brier skill':>13}{'worst season':>14}")
        for method, r in rows.items():
            o = r["overall"]
            print(f"{method:22}{o['calibration_gap']:>9.4f}{o['worst_season_gap']:>18.4f}"
                  f"{o['brier_skill_score']:>+13.4f}{o['worst_season_skill']:>+14.4f}")
        print()
        worst = min(rows, key=lambda m: rows[m]["overall"]["worst_season_skill"])
        best = max(rows, key=lambda m: rows[m]["overall"]["worst_season_skill"])
        print(f"   best in the worst season: {best}; weakest: {worst}")
        print(f"   per-season gap, {best}:")
        for b, v in rows[best]["per_season"].items():
            print(f"     {b}  base {v['base_rate']:.3f}  predicted {v['predicted_mean']:.3f}"
                  f"  gap {v['calibration_gap']:.3f}  skill {v['brier_skill_score']:+.4f}")
        print()

    path = os.path.join(ART, f"experiment_calibration_{a.county}.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=2)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
