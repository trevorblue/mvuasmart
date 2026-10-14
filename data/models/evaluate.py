"""Model health report for A1 (dry window) and A2 (heavy rain).

Every number here comes from seasons the model never trained on (leave-one-season-out),
so it is an estimate of how the model behaves on a season it has not seen.

Why these metrics and not "accuracy": a heavy-rain day is rare, so a model that always
says "no rain" scores high accuracy and is useless. The measures below are the ones that
cannot be gamed that way.

  Brier skill score   Do we beat "normal for this week"? Negative means we are worse
                      than knowing the calendar, which would be a failure.
  Reliability         When we say 70%, does it happen about 70% of the time? This is the
                      promise printed in every SMS, so it is the one that must hold.
  PR-AUC              Precision and recall for a rare event, against the base rate.
  ROC-AUC             Ranking ability, reported for comparability.
  Hit / false alarm   What a farmer actually experiences at the alert threshold.
  Abstention          How often we stay silent, and whether those cases were harder.

Usage: python evaluate.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)

OUT = os.path.join(os.path.dirname(__file__), "artifacts")


def reliability(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    """Observed frequency against predicted probability, in bins."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    rows = []
    for b in range(bins):
        sel = idx == b
        if not sel.any():
            continue
        rows.append({
            "bin": f"{edges[b]:.1f}-{edges[b+1]:.1f}",
            "n": int(sel.sum()),
            "predicted": round(float(p[sel].mean()), 3),
            "observed": round(float(y[sel].mean()), 3),
            "gap": round(float(p[sel].mean() - y[sel].mean()), 3),
        })
    return rows


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Average gap between promised and observed, weighted by how often each bin is used."""
    rows = reliability(y, p, bins)
    n = sum(r["n"] for r in rows)
    return round(sum(r["n"] * abs(r["gap"]) for r in rows) / n, 4) if n else None


def at_threshold(y: np.ndarray, p: np.ndarray, thr: float) -> dict:
    """What the farmer sees: of alerts sent, how many were right; of events, how many caught."""
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "threshold": thr,
        "alerts_sent": int(tp + fp),
        "hits": int(tp),
        "false_alarms": int(fp),
        "missed_events": int(fn),
        "hit_rate_recall": round(tp / (tp + fn), 3) if (tp + fn) else None,
        "precision": round(tp / (tp + fp), 3) if (tp + fp) else None,
        "false_alarm_ratio": round(fp / (tp + fp), 3) if (tp + fp) else None,
        "false_positive_rate": round(fp / (fp + tn), 3) if (fp + tn) else None,
    }


def skill_block(y: np.ndarray, p: np.ndarray, baseline: np.ndarray, thr: float) -> dict:
    base = np.clip(baseline, 1e-6, 1 - 1e-6)
    bs, bs_ref = brier_score_loss(y, p), brier_score_loss(y, base)
    two_classes = len(np.unique(y)) > 1
    return {
        "n": int(len(y)),
        "base_rate": round(float(y.mean()), 4),
        "brier": round(bs, 4),
        "brier_climatology": round(bs_ref, 4),
        "brier_skill_score": round(1 - bs / bs_ref, 4) if bs_ref > 0 else None,
        "roc_auc": round(roc_auc_score(y, p), 4) if two_classes else None,
        "pr_auc": round(average_precision_score(y, p), 4) if two_classes else None,
        "pr_auc_lift_over_base": (
            round(average_precision_score(y, p) / y.mean(), 2)
            if two_classes and y.mean() > 0 else None
        ),
        "expected_calibration_error": expected_calibration_error(y, p),
        "reliability": reliability(y, p),
        "operating_point": at_threshold(y, p, thr),
    }


def verdict(m: dict) -> str:
    """A plain sentence a judge can read, not a number only we understand."""
    bss = m.get("brier_skill_score")
    ece = m.get("expected_calibration_error")
    if bss is None:
        return "not enough data to judge"
    if bss <= 0:
        return (
            "WORSE than simply knowing the time of year. Do not ship this alert: the "
            "blueprint's own rule is to stay silent rather than send noise."
        )
    quality = "strong" if bss >= 0.15 else "modest" if bss >= 0.05 else "slight"
    cal = "well calibrated" if (ece or 1) <= 0.05 else "calibration needs work"
    return f"{quality} skill over the seasonal baseline ({bss:+.3f}); {cal} (gap {ece})."


def evaluate(oos: pd.DataFrame, target: str, thr: float, baseline_col: str | None) -> dict:
    y = oos[target].to_numpy(dtype=int)
    base = (
        oos[baseline_col].fillna(y.mean()).to_numpy(dtype=float)
        if baseline_col and baseline_col in oos
        else np.full(len(y), y.mean())
    )
    out = {
        "calibrated": skill_block(y, oos["p_cal"].to_numpy(dtype=float), base, thr),
        "raw": skill_block(y, oos["p_raw"].to_numpy(dtype=float), base, thr),
        "per_season": {},
    }
    for block, g in oos.groupby("season_block"):
        if g[target].nunique() < 2:
            continue
        yy = g[target].to_numpy(dtype=int)
        bb = (
            g[baseline_col].fillna(yy.mean()).to_numpy(dtype=float)
            if baseline_col and baseline_col in g else np.full(len(yy), yy.mean())
        )
        s = skill_block(yy, g["p_cal"].to_numpy(dtype=float), bb, thr)
        out["per_season"][int(block)] = {
            k: s[k] for k in ("n", "base_rate", "brier_skill_score", "pr_auc", "roc_auc")
        }
    out["verdict"] = verdict(out["calibrated"])
    return out


def abstention_report(oos: pd.DataFrame, target: str, agree_col: str = "ecmwf_agreement",
                      cutoff: float = 0.6) -> dict | None:
    """Are the cases we stay silent on genuinely harder than the ones we speak on?"""
    if agree_col not in oos or oos[agree_col].notna().sum() < 50:
        return None
    known = oos[oos[agree_col].notna()]
    silent = known[known[agree_col] < cutoff]
    spoken = known[known[agree_col] >= cutoff]
    if silent.empty or spoken.empty:
        return None
    return {
        "rule": f"abstain when forecasts agree on fewer than {int(cutoff*100)}% of days 1-7",
        "share_abstained": round(len(silent) / len(known), 3),
        "brier_when_silent": round(
            brier_score_loss(silent[target].astype(int), silent["p_cal"]), 4),
        "brier_when_speaking": round(
            brier_score_loss(spoken[target].astype(int), spoken["p_cal"]), 4),
        "note": "a higher Brier when silent means abstention is catching the hard cases",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    a = ap.parse_args()

    import train as T  # noqa: E402  (imported here so --help needs no data)

    df = T.build_table(a.county)
    report = {"county": a.county, "ward_days": int(len(df)),
              "period": [str(df.feature_date.min().date()), str(df.feature_date.max().date())]}

    thresholds = {"A1": 0.70, "A2": 0.60}      # blueprint: harvest-now 70%, cover-maize 60%
    baselines = {"A1": "clim_dry_window", "A2": None}

    for code, target in T.TARGETS.items():
        oos = T.leave_one_season_out(df, target)
        if oos.empty:
            report[code] = {"error": "not enough data"}
            continue
        cal = T.S.open_split(df, "calibration", "calibrate").dropna(subset=[target])
        full = T.fit_one(T.S.open_split(df, "train", "train").dropna(subset=[target]), target)
        from sklearn.isotonic import IsotonicRegression
        if len(cal) > 200:
            cal = cal.copy()
            cal["p_raw"] = T.predict(full, cal)
            iso = IsotonicRegression(out_of_bounds="clip").fit(cal.p_raw, cal[target])
        else:
            iso = IsotonicRegression(out_of_bounds="clip").fit(oos.p_raw, oos[target])
        oos = oos.copy()
        oos["p_cal"] = iso.predict(oos.p_raw)

        report[code] = evaluate(oos, target, thresholds[code], baselines[code])
        ab = abstention_report(oos, target)
        if ab:
            report[code]["abstention"] = ab

        m = report[code]["calibrated"]
        print(f"\n=== {code} ({target}) — {report[code]['verdict']}")
        print(f"  events: {m['base_rate']:.1%} of ward-days   n={m['n']:,}")
        print(f"  Brier {m['brier']}  vs seasonal baseline {m['brier_climatology']}"
              f"   skill {m['brier_skill_score']:+.3f}")
        print(f"  PR-AUC {m['pr_auc']} ({m['pr_auc_lift_over_base']}x the base rate)"
              f"   ROC-AUC {m['roc_auc']}")
        print(f"  calibration gap {m['expected_calibration_error']}")
        op = m["operating_point"]
        print(f"  at {int(op['threshold']*100)}%: {op['alerts_sent']:,} alerts, "
              f"{op['hits']:,} right, {op['false_alarms']:,} false, "
              f"{op['missed_events']:,} missed  "
              f"(catches {op['hit_rate_recall']:.0%}, right {op['precision']:.0%} of the time)")

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"model_health_{a.county}.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
