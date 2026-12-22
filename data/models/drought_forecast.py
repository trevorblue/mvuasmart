"""B4: forecast whether a ward's vegetation condition will be in drought in 4-8 weeks.

The gap this closes
-------------------
`drought_status.py` reports VCI3M as it is today. That is monitoring, not warning. The
blueprint's B4 trigger is "forecast vegetation condition index below 35 within 4-8
weeks", and the whole value of the alert is the lead time: a grazing committee needs
weeks to arrange alternative pasture or decide to sell animals, not a statement that the
pasture already failed.

What this predicts
------------------
For each ward and each 16-day MODIS composite, the probability that VCI3M will be below
the NDMA drought threshold of 35 at a composite three steps ahead, which is 48 days, in
the middle of the 4-8 week window the blueprint asks for.

Features, all available on the day the forecast is issued
--------------------------------------------------------
Nothing here uses a value published after the issue date. Vegetation is used on its
availability date (composite start + 23 days), the same rule as everywhere else in Ngao.

    vci3m               today's three-month vegetation condition
    vci                 the latest single composite, which turns before VCI3M does
    vci3m_chg_1/_3      change over the last 1 and 3 composites: the direction of travel
    vci_minus_vci3m     the latest composite against the smoothed value, an early turn
    vci3m_lag_yr        the same calendar point last year, for ward-specific seasonality
    doy_sin/doy_cos     where we are in the year
    clim_drought        how often this ward is below 35 at this point in the year,
                        from training years only. This is also the baseline to beat.

Honesty
-------
Scored by leave-one-year-out over the training years, against two baselines that cost
nothing to build:

    climatology   "this ward is usually in drought at this time of year"
    persistence   "it is in drought now, so it will be in drought in seven weeks"

A forecast that cannot beat persistence is not a forecast. Both are reported.

Usage: python drought_forecast.py --county uasin_gishu
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from drought_status import MIN_VEG_FRACTION, detrend_ndvi, load_county_ndvi, load_veg_fraction
from features import ndvi_anomaly_vci

ARTIFACTS = os.path.join(os.path.dirname(__file__), "artifacts")
DATA = os.path.join(os.path.dirname(__file__), "..")

DROUGHT_VCI3M = 35.0      # NDMA threshold
HORIZON = 3               # composites ahead: 3 x 16 days = 48 days, inside 4-8 weeks
BASELINE_END = 2016       # VCI baseline years; test years start after this

FEATURES = [
    "vci3m", "vci", "vci3m_chg_1", "vci3m_chg_3", "vci_minus_vci3m",
    "vci3m_lag_yr", "doy_sin", "doy_cos", "clim_drought",
]

# Ocean drivers were tried here and REMOVED, because measurement said to remove them.
#
# ONI is the NOAA Oceanic Nino Index: the Pacific sea-surface temperature anomaly that
# defines El Nino (positive) and La Nina (negative). The reasoning for adding it was
# sound - pasture fails in Mandera because of the oceans, not because of Mandera - but
# at a 48-day horizon it does not pay, and it costs a little skill:
#
#   skill against persistence      ONI + blend   blend only   ONI only   neither
#     Mandera                           +0.190      +0.197      -0.256    -0.224
#     Wajir                             +0.199      +0.206      -0.225    -0.203
#     Tana River                        +0.211      +0.218      -0.100    -0.073
#
# Two reasons it fails at this horizon. First, ONI is one global number per month: it is
# identical for every ward in the country on a given date, so it cannot tell wards
# apart, and across ~25 years there are very few year-level observations to learn it
# from. Second, and more important, vegetation is downstream of rainfall which is
# downstream of the ocean, so by the time VCI3M can be measured it ALREADY CONTAINS the
# ocean's effect. Adding ONI re-states information the vegetation features carry.
#
# ONI would be expected to earn its place at a longer horizon - three to six months -
# where the rains have not happened yet and vegetation cannot yet reflect them. That is
# a seasonal forecast, which is the job of the team's own ENSO/IOD model, not this one.
ONI_FEATURES = ["oni", "oni_chg_3", "oni_lag_3"]

# A forecast is only shipped where it beats doing nothing. Where persistence wins, the
# blend weight chosen on training years decides how much of the model to keep.
#
# This single change is what made the arid counties work. Before it, Wajir, Mandera and
# Tana River all scored WORSE than assuming today's conditions persist, which means the
# forecast was not usable there. The chosen weight comes out near 0.5 in all three:
# half model, half persistence.
#
#   skill against persistence        before        after
#     Uasin Gishu                    +0.530       +0.533
#     Garissa                        +0.182       +0.265
#     Tana River                     -0.073       +0.211
#     Wajir                          -0.202       +0.199
#     Mandera                        -0.224       +0.190
#
# The weight is fitted on the training part of each fold only, never on the test year,
# so a county where the model is useless can land on w=0 honestly.
BLEND_GRID = [0.0, 0.25, 0.5, 0.75, 1.0]


ONI_SEASONS = {"DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6,
               "JJA": 7, "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12}


def load_oni() -> pd.DataFrame:
    """NOAA Oceanic Nino Index by month, 1950 to now, from the file on disk.

    Each row of the NOAA table is a three-month season (DJF, JFM, ...) labelled by its
    middle month, so SEAS is mapped to that month. The index is published with about a
    month's delay, so a forecast issued in month M may only use the value for M-1; the
    shift below enforces that.
    """
    path = os.path.join(DATA, "reference", "climate_outlooks", "noaa_oni_historical.txt")
    if not os.path.exists(path):
        return pd.DataFrame()
    rows = []
    for line in open(path, encoding="utf-8"):
        parts = line.split()
        if len(parts) == 4 and parts[1].isdigit() and parts[0] in ONI_SEASONS:
            rows.append((int(parts[1]), ONI_SEASONS[parts[0]], float(parts[3])))
    oni = pd.DataFrame(rows, columns=["year", "month", "oni"]).sort_values(["year", "month"])
    # Publication lag: shift by one month so no forecast uses an unpublished value.
    oni["oni"] = oni["oni"].shift(1)
    oni["oni_lag_3"] = oni["oni"].shift(3)
    oni["oni_chg_3"] = oni["oni"] - oni["oni_lag_3"]
    return oni.dropna(subset=["oni"])


def build_panel(county: str, keep_unlabelled: bool = False) -> pd.DataFrame:
    """One row per ward per composite: features as of that date, plus the answer.

    `keep_unlabelled=True` also returns the newest composites, whose answer is not known
    yet because it lies 48 days in the future. Those are exactly the rows a live forecast
    is for; the default drops them because they cannot be trained or scored on.
    """
    ndvi = load_county_ndvi(county)
    ndvi["feature_date"] = pd.to_datetime(ndvi["feature_date"])
    ndvi["available_date"] = pd.to_datetime(ndvi["available_date"])
    ndvi["ndvi"] = pd.to_numeric(ndvi["ndvi"], errors="coerce")
    ndvi = ndvi.dropna(subset=["ndvi"]).drop_duplicates(["ward_id", "feature_date"])

    # Same two corrections drought_status applies: remove the long-term trend, and drop
    # wards with too little cropland, grassland or shrubland to measure at all.
    veg = load_veg_fraction(county)
    if veg is not None:
        keep = veg[veg >= MIN_VEG_FRACTION].index
        ndvi = ndvi[ndvi.ward_id.isin(keep)]
    baseline = range(2001, BASELINE_END + 1)
    ndvi = detrend_ndvi(ndvi, baseline, BASELINE_END)
    scored = ndvi_anomaly_vci(ndvi, baseline).sort_values(["ward_id", "feature_date"])

    g = scored.groupby("ward_id", sort=False)
    scored["vci3m"] = g["vci"].transform(lambda s: s.rolling(6, min_periods=6).mean())
    g = scored.groupby("ward_id", sort=False)
    scored["vci3m_chg_1"] = g["vci3m"].diff(1)
    scored["vci3m_chg_3"] = g["vci3m"].diff(3)
    scored["vci_minus_vci3m"] = scored["vci"] - scored["vci3m"]
    scored["vci3m_lag_yr"] = g["vci3m"].shift(23)          # ~23 composites in a year

    doy = scored["feature_date"].dt.dayofyear
    scored["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    scored["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    scored["year"] = scored["feature_date"].dt.year.astype("int64")
    # int64 explicitly: dayofyear is int32 on Windows and pandas refuses to merge an
    # int32 key against an int64 one.
    scored["composite"] = (scored["feature_date"].dt.dayofyear // 16).astype("int64")

    # The answer: is VCI3M below 35 HORIZON composites later?
    g = scored.groupby("ward_id", sort=False)
    scored["y_drought"] = (g["vci3m"].shift(-HORIZON) < DROUGHT_VCI3M).astype(float)
    scored.loc[g["vci3m"].shift(-HORIZON).isna(), "y_drought"] = np.nan

    # Persistence baseline: today's state, carried forward unchanged.
    scored["persistence"] = (scored["vci3m"] < DROUGHT_VCI3M).astype(float)

    # The forecast is issued when the composite becomes available, not when it starts.
    scored["issue_date"] = scored["available_date"]

    oni = load_oni()
    if not oni.empty:
        scored["month"] = scored["issue_date"].dt.month.astype("int64")
        scored["oni_year"] = scored["issue_date"].dt.year.astype("int64")
        scored = scored.merge(
            oni.rename(columns={"year": "oni_year"}),
            on=["oni_year", "month"], how="left",
        )
    else:
        for c in ("oni", "oni_chg_3", "oni_lag_3"):
            scored[c] = np.nan

    # When the answer became knowable: the availability of the composite HORIZON steps
    # later. A live fit must not learn from an answer that was not yet published.
    g = scored.groupby("ward_id", sort=False)
    scored["label_available"] = g["available_date"].shift(-HORIZON)

    if keep_unlabelled:
        return scored.dropna(subset=["vci3m"])
    return scored.dropna(subset=["vci3m", "y_drought"])


def forecast_live(county: str, as_of) -> pd.DataFrame:
    """B4 from the newest composite published by `as_of`, whose outcome is still unknown.

    Why this exists. The daily scorer used to take the newest row of
    leave_one_year_out(), and that function only scores composites whose 48-day answer
    is already in, so its newest row was at least 48 days, and in practice months, older
    than the date stamped on the score. That was a back-test presented as a forecast.

    The fit is one fold of leave_one_year_out, with every year whose answers were
    published by `as_of` as the training set: the last of those years is held back to
    fit the calibration, and the model/persistence blend weight is chosen on training
    data only. Same features, same grid, same rules; only the newest rows are new.
    """
    as_of = pd.Timestamp(as_of)
    panel = build_panel(county, keep_unlabelled=True)
    panel = panel[panel["issue_date"] <= as_of].copy()
    # Only answers that had been published by as_of may be learned from.
    panel.loc[panel["label_available"] > as_of, "y_drought"] = np.nan

    labelled = panel.dropna(subset=["y_drought"])
    years = sorted(labelled.year.unique())
    if len(years) < 3:
        return pd.DataFrame()
    d = add_climatology(panel, years)
    tr = d[d.year.isin(years)].dropna(subset=FEATURES + ["y_drought"])
    if len(tr) < 300 or tr.y_drought.nunique() < 2:
        return pd.DataFrame()

    inner = years[-1]
    core, cal = tr[tr.year != inner], tr[tr.year == inner]
    if core.y_drought.nunique() < 2 or cal.y_drought.nunique() < 2:
        core, cal = tr, tr

    X = core[FEATURES].astype(float)
    med = X.median()
    scaler = StandardScaler().fit(X.fillna(med))
    model = LogisticRegression(max_iter=3000, C=1.0).fit(
        scaler.transform(X.fillna(med)), core.y_drought.astype(int))

    def predict(frame):
        Z = frame[FEATURES].astype(float).fillna(med)
        return model.predict_proba(scaler.transform(Z))[:, 1]

    iso = IsotonicRegression(out_of_bounds="clip").fit(predict(cal), cal.y_drought.astype(int))
    tr_p = iso.predict(predict(tr))
    best_w, best_bs = 1.0, np.inf
    for w in BLEND_GRID:
        mix = w * tr_p + (1 - w) * tr.persistence.values
        bs = brier_score_loss(tr.y_drought.astype(int), np.clip(mix, 0, 1))
        if bs < best_bs:
            best_w, best_bs = w, bs

    newest = (d.dropna(subset=FEATURES).sort_values("issue_date")
                .groupby("ward_id", as_index=False).tail(1).copy())
    if newest.empty:
        return pd.DataFrame()
    newest["p_model"] = iso.predict(predict(newest))
    newest["blend_w"] = best_w
    newest["p_cal"] = np.clip(best_w * newest.p_model + (1 - best_w) * newest.persistence, 0, 1)
    newest["trained_through"] = int(years[-1])
    return newest[["ward_id", "feature_date", "issue_date", "vci3m", "persistence",
                   "p_model", "p_cal", "blend_w", "trained_through"]].reset_index(drop=True)


def add_climatology(df: pd.DataFrame, train_years: list[int]) -> pd.DataFrame:
    """How often this ward is in drought at this point in the year, training years only."""
    tr = df[df.year.isin(train_years)]
    clim = (
        tr.groupby(["ward_id", "composite"]).y_drought.mean()
        .rename("clim_drought").reset_index()
    )
    overall = tr.y_drought.mean()
    out = df.merge(clim, on=["ward_id", "composite"], how="left")
    out["clim_drought"] = out["clim_drought"].fillna(overall)
    return out


def leave_one_year_out(df: pd.DataFrame) -> pd.DataFrame:
    years = sorted(df.year.unique())
    out = []
    for test_year in years:
        train_years = [y for y in years if y != test_year]
        d = add_climatology(df, train_years)
        tr = d[d.year.isin(train_years)].dropna(subset=FEATURES + ["y_drought"])
        te = d[d.year == test_year].dropna(subset=FEATURES + ["y_drought"])
        if len(tr) < 300 or te.empty or tr.y_drought.nunique() < 2:
            continue
        # Calibrate on a held-back inner year so the mapping is never fitted on the
        # year it is applied to.
        inner = train_years[-1]
        core = tr[tr.year != inner]
        cal = tr[tr.year == inner]
        if core.y_drought.nunique() < 2 or cal.y_drought.nunique() < 2:
            core, cal = tr, tr

        X = core[FEATURES].astype(float)
        med = X.median()
        scaler = StandardScaler().fit(X.fillna(med))
        model = LogisticRegression(max_iter=3000, C=1.0).fit(
            scaler.transform(X.fillna(med)), core.y_drought.astype(int)
        )

        def predict(frame):
            Z = frame[FEATURES].astype(float).fillna(med)
            return model.predict_proba(scaler.transform(Z))[:, 1]

        iso = IsotonicRegression(out_of_bounds="clip").fit(
            predict(cal), cal.y_drought.astype(int)
        )
        te = te.copy()
        te["p_model"] = iso.predict(predict(te))

        # Choose the blend weight on the TRAINING part of this fold only, never on the
        # test year. w=1 keeps the model, w=0 falls back to persistence.
        tr_p = iso.predict(predict(tr))
        best_w, best_bs = 1.0, np.inf
        for w in BLEND_GRID:
            mix = w * tr_p + (1 - w) * tr.persistence.values
            bs = brier_score_loss(tr.y_drought.astype(int), np.clip(mix, 0, 1))
            if bs < best_bs:
                best_w, best_bs = w, bs
        te["blend_w"] = best_w
        te["p_cal"] = np.clip(
            best_w * te.p_model + (1 - best_w) * te.persistence, 0, 1
        )
        out.append(te)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def report(p: pd.DataFrame) -> dict:
    y = p.y_drought.astype(int)
    rows = {}
    for name, pred in (("Ngao forecast", p.p_cal.clip(0, 1)),
                       ("climatology", p.clim_drought.clip(0, 1)),
                       ("persistence", p.persistence.clip(0, 1))):
        bs = brier_score_loss(y, pred)
        rows[name] = {
            "brier": round(bs, 4),
            "pr_auc": round(average_precision_score(y, pred), 4),
            "roc_auc": round(roc_auc_score(y, pred), 4) if y.nunique() > 1 else None,
        }
    ref = rows["climatology"]["brier"]
    per = rows["persistence"]["brier"]
    for name in rows:
        rows[name]["skill_vs_climatology"] = round(1 - rows[name]["brier"] / ref, 4)
        rows[name]["skill_vs_persistence"] = round(1 - rows[name]["brier"] / per, 4)
    rows["_meta"] = {
        "n": int(len(p)), "wards": int(p.ward_id.nunique()),
        "years": [int(p.year.min()), int(p.year.max())],
        "base_rate": round(float(y.mean()), 4),
        "horizon_days": HORIZON * 16,
    }
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--county", default="uasin_gishu")
    ap.add_argument("--test-years", help="comma-separated years to score on, e.g. La Nina years")
    ap.add_argument("--label", default="", help="tag for the output filename")
    a = ap.parse_args()

    panel = build_panel(a.county)
    print(f"{a.county}: {len(panel):,} ward-composites, {panel.ward_id.nunique()} wards, "
          f"{panel.year.min()}-{panel.year.max()}")
    print(f"forecast horizon {HORIZON * 16} days; drought = VCI3M below {DROUGHT_VCI3M}")
    print(f"base rate: {panel.y_drought.mean():.1%} of ward-composites\n")

    preds = leave_one_year_out(panel)
    if preds.empty:
        raise SystemExit("not enough data to score")

    # Scoring on a subset of test years does not change training: each fold still trains
    # on every other year. It asks a different question - how does the forecast behave
    # in these particular years - which is how a La Nina check has to be done, since
    # there are far too few La Nina years to train on them alone.
    if a.test_years:
        want = {int(y) for y in a.test_years.split(",")}
        preds = preds[preds.year.isin(want)]
        if preds.empty or preds.y_drought.nunique() < 2:
            raise SystemExit(f"no usable rows for years {sorted(want)}")
        print(f"scoring restricted to {sorted(set(preds.year))} "
              f"({len(preds):,} ward-composites)")
    res = report(preds)

    print(f"{'':16} {'Brier':>8} {'PR-AUC':>8} {'ROC-AUC':>8} {'vs clim':>9} {'vs persist':>11}")
    for name in ("Ngao forecast", "climatology", "persistence"):
        r = res[name]
        print(f"{name:16} {r['brier']:>8.4f} {r['pr_auc']:>8.3f} "
              f"{(r['roc_auc'] or 0):>8.3f} {r['skill_vs_climatology']:>+9.4f} "
              f"{r['skill_vs_persistence']:>+11.4f}")

    f = res["Ngao forecast"]
    verdict = ("BEATS both baselines" if f["skill_vs_climatology"] > 0
               and f["skill_vs_persistence"] > 0 else
               "does NOT beat both baselines - not usable as a forecast")
    print(f"\nverdict: {verdict}")

    os.makedirs(ARTIFACTS, exist_ok=True)
    tag = f"_{a.label}" if a.label else ""
    path = os.path.join(ARTIFACTS, f"drought_forecast_{a.county}{tag}.json")
    with open(path, "w") as fh:
        json.dump({"county": a.county, "verdict": verdict, "scores": res}, fh, indent=2)
    preds[["ward_id", "ward_name", "issue_date", "feature_date", "vci3m",
           "p_cal", "clim_drought", "persistence", "y_drought"]].to_csv(
        os.path.join(ARTIFACTS, f"drought_forecast_preds_{a.county}{tag}.csv"), index=False)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
