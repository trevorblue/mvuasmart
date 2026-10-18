"""Does terrain improve the drought forecast? Measure it rather than argue about it.

The question this answers
-------------------------
B4 forecasts whether a ward's VCI3M will fall below NDMA's drought threshold of 35 in
48 days. Every one of its nine inputs is derived from vegetation: VCI now, VCI three
composites ago, how fast it is changing, where in the year we are.

It uses NO terrain. But terrain is exactly the kind of thing that should matter to
pasture: a ward with low ground that holds water after rain should green up more and dry
out more slowly than a ward of bare rock at the same VCI today. Two wards can look
identical to a vegetation index and behave completely differently a month later.

Those terrain numbers already exist here. `ngao_static_<county>.csv` carries the HAND
height-above-drainage model (Nobre et al. 2011), the JRC Global Surface Water occurrence,
and the ESA WorldCover land-cover fractions - all of them outputs of published methods
rather than raw pixels, which makes this a test of the hybrid idea: feed a physical
model's output into a statistical model as an input.

The honest framing
------------------
This is an experiment, not a change to a shipped model. B4's published result - beats
climatology AND persistence in six counties, in both ENSO phases - belongs to the
nine-feature version. If terrain helps, that is a candidate for a future retrain with a
NEW sealed split; it does not retroactively improve the number already quoted.

Validation is leave-one-year-out on the training years, the same scheme B4 itself uses,
so nothing here touches a sealed season.

Usage: python data/models/experiment_terrain_in_b4.py --county garissa
"""
from __future__ import annotations

import argparse
import json
import os
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

import drought_forecast as D  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "raw_exports")
ART = os.path.join(HERE, "artifacts")

# Published-method outputs, not raw pixels. Each is the result of somebody's model.
TERRAIN = [
    "frac_hand_lt5m",        # HAND, Nobre 2011: share of the ward within 5 m of drainage
    "water_occurrence_pct",  # JRC Global Surface Water: how often it is wet
    "frac_often_water",      # the same, thresholded
    "frac_grassland",        # ESA WorldCover
    "frac_shrubland",
    "frac_trees",
    "frac_built",            # built-up: the term that broke the first drought index
]


def load_static(county: str) -> pd.DataFrame | None:
    path = os.path.join(RAW, county, f"ngao_static_{county}.csv")
    if not os.path.exists(path):
        return None
    s = pd.read_csv(path)
    keep = ["ward_id"] + [c for c in TERRAIN if c in s.columns]
    return s[keep].drop_duplicates("ward_id")


def loyo(df: pd.DataFrame, feats: list[str]) -> dict:
    """Leave-one-year-out, exactly the scheme B4 validates with."""
    feats = [f for f in feats if f in df.columns]
    years = sorted(df.year.unique())
    test_years = [y for y in years if y > D.BASELINE_END]
    ys, ps = [], []
    for ty in test_years:
        tr = df[(df.year != ty) & (df.year <= D.BASELINE_END)].dropna(
            subset=feats + ["y_drought"])
        te = df[df.year == ty].dropna(subset=feats + ["y_drought"])
        if te.empty or tr.y_drought.nunique() < 2:
            continue
        med = tr[feats].median()
        sc = StandardScaler().fit(tr[feats].fillna(med))
        m = LogisticRegression(max_iter=2000, C=1.0, class_weight="balanced")
        m.fit(sc.transform(tr[feats].fillna(med)), tr.y_drought.astype(int))
        p = m.predict_proba(sc.transform(te[feats].fillna(med)))[:, 1]
        ys.append(te.y_drought.astype(int))
        ps.append(pd.Series(p, index=te.index))
    if not ys:
        return {}
    y = pd.concat(ys)
    p = pd.concat(ps).clip(0, 1)
    base = df.loc[y.index, "clim_drought"].clip(0, 1)
    bs = brier_score_loss(y, p)
    return {
        "n": int(len(y)),
        "roc_auc": round(float(roc_auc_score(y, p)), 4),
        "brier": round(float(bs), 4),
        "skill_vs_climatology": round(1 - bs / brier_score_loss(y, base), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="garissa")
    a = ap.parse_args()

    panel = D.build_panel(a.county)
    panel["year"] = pd.to_datetime(panel.feature_date).dt.year
    train_years = [y for y in sorted(panel.year.unique()) if y <= D.BASELINE_END]
    panel = D.add_climatology(panel, train_years)

    static = load_static(a.county)
    if static is None:
        raise SystemExit(f"no ngao_static_{a.county}.csv; terrain cannot be tested here")
    have = [c for c in TERRAIN if c in static.columns]
    panel = panel.merge(static, on="ward_id", how="left")

    print(f"{a.county}: {len(panel):,} ward-composites, {panel.ward_id.nunique()} wards")
    print(f"terrain features available: {', '.join(have)}\n")

    runs = {
        "B4 as shipped (vegetation only)": D.FEATURES,
        "+ terrain": D.FEATURES + have,
        "terrain only": have,
    }
    out = {}
    print(f"  {'configuration':<34}{'n':>8}{'ROC-AUC':>10}{'Brier':>9}{'skill':>9}")
    for name, feats in runs.items():
        r = loyo(panel, feats)
        out[name] = r
        if r:
            print(f"  {name:<34}{r['n']:>8,}{r['roc_auc']:>10.4f}"
                  f"{r['brier']:>9.4f}{r['skill_vs_climatology']:>+9.4f}")

    base = out.get("B4 as shipped (vegetation only)", {})
    plus = out.get("+ terrain", {})
    if base and plus:
        d_auc = plus["roc_auc"] - base["roc_auc"]
        d_sk = plus["skill_vs_climatology"] - base["skill_vs_climatology"]
        print(f"\n  terrain changes ROC-AUC by {d_auc:+.4f} and skill by {d_sk:+.4f}")
        if d_auc > 0.005:
            print("  -> WORTH A RETRAIN. Needs a new sealed split before it ships.")
        elif abs(d_auc) <= 0.005:
            print("  -> NO MEASURABLE GAIN. Terrain adds nothing the vegetation index\n"
                  "     does not already carry, which is itself a finding: VCI already\n"
                  "     encodes the ground it grew on.")
        else:
            print("  -> HURTS. Do not add it.")

    os.makedirs(ART, exist_ok=True)
    path = os.path.join(ART, f"experiment_terrain_b4_{a.county}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"county": a.county, "terrain_features": have,
                   "validation": "leave-one-year-out on training years only",
                   "note": "experiment; the shipped B4 result belongs to the "
                           "vegetation-only model",
                   "results": out}, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
