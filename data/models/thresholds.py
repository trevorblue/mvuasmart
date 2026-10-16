"""Choose each alert's threshold from the cost of being wrong, not from a round number.

The blueprint's rule: "Set thresholds by the cost of being wrong. 'Harvest now' needs high
confidence, because a wrong call soaks a crop. 'Cover your maize' can fire lower, because
covering costs little."

That is an economic decision, so it is made economically. For each candidate threshold we
count what the farmer actually experiences and price it:

    total cost = (missed events x cost of a miss) + (false alarms x cost of a false alarm)

and pick the threshold with the lowest total. The ratio between those two costs is the
only judgement call, and it is stated openly below rather than hidden in a 0.70.

Chosen on TRAINING seasons only. 2019 and 2021 stay sealed.

Usage: python thresholds.py --county uasin_gishu --rain era5
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(__file__), "artifacts")

# Cost of a miss relative to a false alarm. Our choice, argued from the blueprint:
#
# A1 "harvest now": a missed dry window means the farmer harvests later and may lose the
#   window; a false alarm means they cut maize into rain, which soaks the crop. A wrong
#   ACT is the expensive error, so a miss is cheap relative to a false alarm.
#
# A2 "cover your maize": a missed heavy-rain day soaks maize already spread to dry; a
#   false alarm costs the farmer ten minutes with a tarpaulin. The blueprint says this
#   one "can fire lower, because covering costs little", so a miss is far more expensive.
MISS_COST_RATIO = {
    "A1": 0.5,     # a false alarm costs twice what a miss costs
    "A2": 8.0,     # a miss costs eight times what a false alarm costs
}

# Floors from the blueprint, so cost optimisation cannot produce an absurd threshold.
#
# A2 = 0.15 is a ratified team decision, taken on 15 October 2026, and it replaces the
# 60% in the blueprint's trigger column. The measurement behind it, on training seasons:
#
#     threshold   alerts in 9 seasons   heavy-rain events caught   right when it fires
#     0.60 (blueprint)            49                        3%                    57%
#     0.15 (decided)           2,208                       52%                    25%
#
# Heavy rain falls on 3.7% of ward-days. A calibrated model almost never reports 60%
# confidence in an event that rare, because saying so would be false, so at the
# blueprint threshold A2 fires 49 times in nine seasons and misses 97% of storms: the
# alert exists on paper and does nothing in the field. The asymmetry justifies the low
# threshold — a false alarm costs a farmer a few minutes with a tarpaulin, a miss costs
# maize to mould and then aflatoxin — and it is why MISS_COST_RATIO["A2"] is 8.
MIN_THRESHOLD = {"A1": 0.50, "A2": 0.15}


def cost_curve(y: np.ndarray, p: np.ndarray, miss_cost: float) -> pd.DataFrame:
    """Expected cost at every candidate threshold, plus what the farmer experiences."""
    rows = []
    for thr in np.round(np.arange(0.05, 0.96, 0.01), 2):
        pred = p >= thr
        tp = int((pred & (y == 1)).sum())
        fp = int((pred & (y == 0)).sum())
        fn = int((~pred & (y == 1)).sum())
        rows.append({
            "threshold": float(thr),
            "alerts": tp + fp,
            "hits": tp,
            "false_alarms": fp,
            "missed": fn,
            "recall": round(tp / max(tp + fn, 1), 4),
            "precision": round(tp / max(tp + fp, 1), 4) if tp + fp else 0.0,
            "cost": round(fn * miss_cost + fp * 1.0, 1),
        })
    return pd.DataFrame(rows)


def choose(code: str, y: np.ndarray, p: np.ndarray) -> dict:
    ratio = MISS_COST_RATIO[code]
    curve = cost_curve(y, p, ratio)
    allowed = curve[curve.threshold >= MIN_THRESHOLD[code]]
    best = allowed.loc[allowed.cost.idxmin()]
    return {
        "alert_type": code,
        "miss_cost_relative_to_false_alarm": ratio,
        "minimum_threshold": MIN_THRESHOLD[code],
        "chosen_threshold": float(best.threshold),
        "at_chosen": {
            "alerts": int(best.alerts), "hits": int(best.hits),
            "false_alarms": int(best.false_alarms), "missed": int(best.missed),
            "catches_pct": round(float(best.recall) * 100, 1),
            "right_pct": round(float(best.precision) * 100, 1),
        },
        "curve": curve.to_dict(orient="records"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    ap.add_argument("--rain", default="chirps", choices=["chirps", "era5"])
    a = ap.parse_args()

    import train as T

    df = T.build_table(a.county, a.rain)
    out = {"county": a.county, "rain_source": a.rain, "chosen_on": "training seasons only"}

    for code, target in T.TARGETS.items():
        oos = T.leave_one_season_out(df, target, T.features_for(code))
        if oos.empty:
            continue
        y = oos[target].to_numpy(dtype=int)
        p = oos["p_cal"].to_numpy(dtype=float)
        res = choose(code, y, p)
        out[code] = res

        c = res["at_chosen"]
        print(
            f"{code}: threshold {res['chosen_threshold']:.2f}  "
            f"-> {c['alerts']:,} alerts, {c['hits']:,} right, {c['false_alarms']:,} false, "
            f"{c['missed']:,} missed  (catches {c['catches_pct']}%, "
            f"right {c['right_pct']}% of the time)"
        )
        # Show what the blueprint's round number would have given, for comparison.
        default = 0.70 if code == "A1" else 0.60
        row = pd.DataFrame(res["curve"]).set_index("threshold").loc[default]
        print(
            f"     for comparison, at {default:.2f}: {int(row.alerts):,} alerts, "
            f"catches {row.recall:.0%}, right {row.precision:.0%}"
        )

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"thresholds_{a.county}.json")
    with open(path, "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
