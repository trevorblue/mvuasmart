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
    # Re-measured 22 Dec 2026 on corrected rainfall. The earlier figures (A1 0.948 /
    # 0.916, A2 0.867 / 0.844) were inflated: eight wards had no CHIRPS record at all and
    # their missing rain was being read as "no event", which fabricated 11,168 of 43,276
    # training answers. CHIRPS was re-extracted through Earth Engine for all 31 wards and
    # the labels now return NaN where rain is unknown.
    "A1": "validated: ROC-AUC 0.860 leave-one-season-out, and 0.810 with Brier skill "
          "+0.282 on the sealed 2026 short rains, a season never trained on",
    # A2 is published WITH its failure, because a farmer acting on it in a dry season
    # would be misled. See artifacts/holdout_v2_uasin_gishu_result.json.
    "A2": "PARTLY VALIDATED: ROC-AUC 0.821 leave-one-season-out, but FAILED the sealed "
          "2026 season (Brier skill -0.702, worse than climatology) because heavy rain "
          "fell on 1.9% of ward-days and it predicted 9.8%. Do not rely on it in a "
          "suppressed-rainfall season",
    "A3": "equation validated against published ASABE D245.6 tables",
    "A4": "ward ranking validated on 3 held-out floods (2007, 2011, 2015)",
    "B1": "UNVALIDATED: GloFAS rule, never tested against an observed flood",
    "B2": "ward ranking validated on 3 held-out floods; sub-daily rain not available",
    "B3": "UNVALIDATED: failed the 2018 Wajir test, 1 day of warning. Stage 2 needs livestock reports",
    "B4": "validated: beats climatology and persistence in 5 counties, both ENSO phases",
    # B4_OBS needs its own entry. Stripping "_OBS" and reusing B4's text let a
    # MEASUREMENT inherit a FORECAST's validation, which is the single most misleading
    # thing this file could do: nothing was validated here, because there is no
    # prediction to be right or wrong about. The threshold is NDMA's, published.
    "B4_OBS": "not a forecast: observed VCI3M against NDMA's published drought "
              "threshold of 35. Nothing to validate - it is a measurement",
    "C1": "UNCALIBRATED conditions index, county level only",
}


def decide(p: pd.Series, act: float, watch: float) -> pd.Series:
    return pd.Series(
        np.where(p >= act, "ACT", np.where(p >= watch, "WATCH", "NONE")), index=p.index
    )


# How old an input may be before its alert ABSTAINS. An alert about "the next 48 hours"
# computed from a forecast issued weeks earlier is not cautious, it is wrong with today's
# date on it. Until 22 Dec 2026 nothing here checked, and the A1/A2 rows dated
# 2026-10-15 were built from the 31 Jan 2026 forecast.
MAX_AGE_DAYS = {
    "gfs": 1,       # A1, A2, A4, B2: about the days after the issue date
    "era5": 12,     # A3: ERA5-Land arrives about five days late by design
    "ndvi": 32,     # B4, B4_OBS, B3: a new composite is published every 16 days
    "glofas": 2,    # B1: the ensemble's issue date
    "chirps": 45,   # C1: final CHIRPS lands about three weeks late
}


def stale_reason(source: str, newest, as_of: pd.Timestamp) -> str | None:
    """None when `newest` is recent enough for `source`; otherwise why to abstain."""
    if newest is None or pd.isna(newest):
        return f"stale: no {source} data on disk"
    age = (as_of - pd.Timestamp(newest)).days
    if age > MAX_AGE_DAYS[source]:
        return (f"stale: newest {source} is {pd.Timestamp(newest).date()}, "
                f"{age} days old (limit {MAX_AGE_DAYS[source]})")
    return None


def abstain(ward_ids, as_of: pd.Timestamp, code: str, version: str, reason: str,
            features_as_of=None) -> pd.DataFrame:
    """Rows that say why no score was produced, so the gap is visible on every screen."""
    ids = list(ward_ids)
    return pd.DataFrame({
        "ward_id": ids,
        "score_date": as_of.date().isoformat(),
        "alert_type": code,
        "raw_score": np.nan,
        "probability": np.nan,
        "decision": "ABSTAIN",
        "model_version": version,
        "confidence_pct": np.nan,
        "confidence_basis": "none: abstained",
        "abstain_reason": reason[:200],
        "features_as_of": features_as_of,
    })


def newest_complete(live: pd.DataFrame) -> pd.DataFrame:
    """Each ward's newest issue day whose forecast days 1-5 are all present."""
    need = [f"gfs_d{k}_mm" for k in range(1, 6)]
    return (live.dropna(subset=need).sort_values("feature_date")
                .groupby("ward_id", as_index=False).tail(1))


def score_farmer(as_of: pd.Timestamp, live: pd.DataFrame) -> pd.DataFrame:
    """A1 and A2 from the trained models, on today's forecast.

    Fitted on the labelled history (build_table), scored on the live features
    (build_live_features). The live features need no answer, so they reach the issue
    day itself. Scoring from build_table, as this did until 22 Dec 2026, could never
    reach a day whose rain had not yet fallen.
    """
    import train as T

    rows = []
    version = "ngao-logistic-2026.10"
    latest = newest_complete(live)
    reasons = {w: stale_reason("gfs", latest.loc[latest.ward_id == w, "feature_date"].max(),
                               as_of)
               for w in sorted(live.ward_id.unique())}
    for reason in sorted({r for r in reasons.values() if r}):
        ids = [w for w, r in reasons.items() if r == reason]
        for code in T.TARGETS:
            rows.append(abstain(ids, as_of, code, version, reason))
    latest = latest[latest.ward_id.map(lambda w: reasons.get(w) is None)].copy()
    if latest.empty:
        return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()

    # Humidity, temperature and soil come from ERA5-Land, about five days late. If the
    # refresh failed and they are older than the limit, use the training median, which is
    # what the model already does for any missing input, rather than a stale value.
    era5_cols = [c for c in ("soil_moist_top", "soil_moist_root", "rh_mean_pct",
                             "t2m_mean_c", "emc_pct", "emc_gap_to_safe") if c in latest]
    old = latest.era5_date.isna() | (
        (latest.feature_date - latest.era5_date).dt.days > MAX_AGE_DAYS["era5"])
    if old.any():
        latest.loc[old, era5_cols] = np.nan
        print(f"  ERA5 too old for {int(old.sum())} wards: their humidity and soil "
              f"inputs fall back to the training median")

    df = T.build_table(FARMER_COUNTY)
    df["feature_date"] = pd.to_datetime(df["feature_date"])

    # A ward with no observed-rain history has no climatology and no labels, so the model
    # has never learned anything about it and would be extrapolating from the training
    # median. Eight wards were silently in that state until 22 Dec 2026 and still produced
    # confident scores. Now they abstain.
    known = set(df.dropna(subset=["clim_dry_window"]).ward_id.unique())
    unknown = [w for w in latest.ward_id if w not in known]
    if unknown:
        for code in T.TARGETS:
            rows.append(abstain(unknown, as_of, code, version,
                                "no observed-rainfall history for this ward, so the "
                                "model has no basis here"))
        latest = latest[latest.ward_id.isin(known)]
        print(f"  {len(unknown)} wards abstained: no rainfall history")
    if latest.empty:
        return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()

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
            "model_version": version,
            "features_as_of": latest.feature_date.dt.date.values,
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
        # The live forecast, from the newest composite published by as_of. Until 22 Dec
        # 2026 this took the newest row of leave_one_year_out(), which only scores
        # composites whose 48-day answer is already in: a back-test, not a forecast.
        try:
            latest = DF.forecast_live(county, as_of)
            w = float(latest.blend_w.mean()) if not latest.empty else 1.0
        except Exception as exc:
            print(f"  {county}: drought forecast unavailable ({type(exc).__name__}: {exc})")
            latest, w = pd.DataFrame(), 1.0

        if not latest.empty:
            why = stale_reason("ndvi", latest.issue_date.max(), as_of)
            if why:
                rows.append(abstain(latest.ward_id, as_of, "B4",
                                    "ngao-drought-48d-2026.10", why))
                latest = latest.iloc[0:0]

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
                "features_as_of": pd.to_datetime(latest.feature_date).dt.date.values,
            })
            rows.append(out)

        obs = status.dropna(subset=["vci3m"])
        if not obs.empty and "available_date" in obs:
            why = stale_reason("ndvi", pd.to_datetime(obs.available_date).max(), as_of)
            if why:
                rows.append(abstain(obs.ward_id, as_of, "B4_OBS",
                                    "ngao-vci3m-observed-2026.10", why))
                obs = obs.iloc[0:0]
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
                "features_as_of": pd.to_datetime(obs.feature_date).dt.date.values,
            }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_rules(as_of: pd.Timestamp, live: pd.DataFrame) -> pd.DataFrame:
    """A3, A4, B2 from the rules, on the same live features A1 and A2 use."""
    import rules as R

    rows = []
    try:
        everyone = newest_complete(live)
        static = pd.read_csv(os.path.join(RAW, FARMER_COUNTY,
                                          f"ngao_static_{FARMER_COUNTY}.csv"))
        # A4 and B2 read the forecast, so they abstain when the forecast is old.
        gfs_why = everyone.feature_date.map(lambda d: stale_reason("gfs", d, as_of))
        latest = everyone[gfs_why.isna()]
        for reason in sorted(set(gfs_why.dropna())):
            ids = everyone.ward_id[gfs_why == reason]
            for code in ("A4", "B2"):
                rows.append(abstain(ids, as_of, code, "ngao-flood-rule-2026.10", reason))
        for code, cropland in (("A4", True), ("B2", False)):
            if latest.empty:
                break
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
                "features_as_of": fl.feature_date.dt.date.values,
            }))
        # A3 reads the air (humidity, temperature), which comes from ERA5-Land.
        era_why = everyone.era5_date.map(lambda d: stale_reason("era5", d, as_of))
        for reason in sorted(set(era_why.dropna())):
            rows.append(abstain(everyone.ward_id[era_why == reason], as_of, "A3",
                                "ngao-aflatoxin-henderson-2026.10", reason))
        air = everyone[era_why.isna()]
        af = R.aflatoxin_risk(air) if not air.empty else pd.DataFrame()
        if not af.empty:
            af = af.merge(air[["ward_id", "era5_date"]], on="ward_id", how="left")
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
                "features_as_of": pd.to_datetime(af.era5_date).dt.date.values,
            }))
    except Exception as exc:
        print(f"  rules unavailable: {type(exc).__name__}: {exc}")
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_river(as_of: pd.Timestamp) -> pd.DataFrame:
    """B1: river flooding, from the GloFAS ensemble forecast.

    Only counties that actually have an ensemble export get a row. Garissa has one
    because the Tana runs through it; a county with no gauged river on the ensemble grid
    gets nothing, which is correct - a river flood alert for a ward with no river is not
    a cautious alert, it is a wrong one.

    The 5-year return level is GloFAS's own for the Tana at Garissa. It is a property of
    that river at that point, so it is not reused for another county's river, and a
    county without a known return level is skipped rather than given this one.
    """
    import rules as R

    RETURN_LEVEL_5YR = {"garissa": 1045.0}      # GloFAS, Tana at Garissa
    rows = []
    for county, rl5 in RETURN_LEVEL_5YR.items():
        version = "ngao-glofas-rule-2026.10"
        live_path = os.path.join(RAW, county, "glofas_ensemble_forecast_30d_live.csv")
        path = live_path if os.path.exists(live_path) else os.path.join(
            RAW, county, "glofas_ensemble_forecast_30d.csv")
        ward_ids = pd.read_csv(os.path.join(RAW, county, "wards.csv")).ward_id
        if not os.path.exists(path):
            rows.append(abstain(ward_ids, as_of, "B1", version,
                                "stale: no GloFAS ensemble forecast on disk"))
            continue
        ens = pd.read_csv(path)
        ens["time"] = pd.to_datetime(ens["time"])
        # The live file records when it was fetched; the hackathon snapshot does not, so
        # its first forecast day stands in for the issue day.
        issued = (pd.to_datetime(ens["issue_date"]).max() if "issue_date" in ens
                  else ens["time"].min())
        why = stale_reason("glofas", issued, as_of)
        if why:
            rows.append(abstain(ward_ids, as_of, "B1", version, why))
            print(f"  {county}: {why}")
            continue
        # The forecast window that matters is the next week: a herder moving animals acts
        # on days, not on the far end of a 30-day run.
        window = ens[(ens.time >= as_of) & (ens.time <= as_of + pd.Timedelta(days=7))]
        if window.empty:
            print(f"  {county}: ensemble does not cover {as_of.date()}, skipped")
            continue
        fl = R.river_flood_risk(window, rl5)
        if fl.empty:
            continue
        # One row per ward: the worst day in the window, because that is the day the
        # instruction is about.
        rank = {"ACT": 0, "WATCH": 1, "NONE": 2}
        fl = (fl.assign(_r=fl.decision.map(rank))
                .sort_values(["ward_id", "_r", "probability"],
                             ascending=[True, True, False])
                .drop_duplicates("ward_id"))
        rows.append(pd.DataFrame({
            "ward_id": fl.ward_id.values,
            "score_date": as_of.date().isoformat(),
            "alert_type": "B1",
            "raw_score": fl.probability.values,
            "probability": fl.probability.values,
            "decision": fl.decision.values,
            "model_version": version,
            "confidence_pct": np.nan,
            "confidence_basis": "none: share of forecast members, not a calibrated model",
            "abstain_reason": fl.get("reason"),
            "features_as_of": pd.Timestamp(issued).date(),
        }))
        print(f"  {county}: {len(fl)} wards, "
              f"{int((fl.decision == 'ACT').sum())} ACT, "
              f"{int((fl.decision == 'WATCH').sum())} WATCH")
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_rvf(as_of: pd.Timestamp) -> pd.DataFrame:
    """B3: Rift Valley fever, stage 1 only.

    Stage 1 is satellite weather and vegetation and it is all that can be computed here.
    Stage 2 needs animals that are already sick, which no satellite can see and which
    only arrives through a vet-confirmed report. So every row this writes is capped at
    WATCH, and the database view v_rvf_decision is what raises it to ACT once a report
    exists.

    The cap is applied here as well as in the view, on purpose. A row that said ACT in
    risk_scores would show ACT on any screen reading risk_scores directly, and the whole
    point of the two-stage rebuild was that a vaccination instruction cannot be reached
    from satellite data alone.
    """
    import drought_status as DS
    import rules as R

    rows = []
    for county in HERDER_COUNTIES:
        try:
            ndvi = DS.load_county_ndvi(county)
            if ndvi is None or ndvi.empty:
                print(f"  {county}: no NDVI, skipped")
                continue
            ndvi["feature_date"] = pd.to_datetime(ndvi["feature_date"])
            ndvi_published = pd.to_datetime(ndvi["available_date"]).max()
            county_wards = ndvi.ward_id.unique()

            # load_county_ndvi returns raw NDVI. The rule wants ndvi_anom: how far above
            # normal this ward's greenness is for this time of year.
            #
            # Detrended first, and that is not optional. A raw anomaly against a
            # twenty-year mean is exactly the bug that made the drought index rank wards
            # by how built-up they were: a ward that has been greening for two decades
            # reads permanently positive against its own old average, so it would sit in
            # a fake Rift Valley fever signal every year regardless of the rain. Fitting
            # the trend on the baseline years only and levelling to a reference year
            # takes that out. Same fix, same reason, as drought_status.
            baseline = range(2001, 2021)
            ref = 2020
            ndvi = DS.detrend_ndvi(ndvi, baseline, ref)
            col = "ndvi_detrended" if "ndvi_detrended" in ndvi.columns else "ndvi"

            ndvi["_doy"] = ndvi.feature_date.dt.dayofyear
            ndvi["month"] = ndvi.feature_date.dt.month
            # The seasonal normal, per ward per composite period, from the baseline years
            # only. Nothing after `ref` contributes, so no future information enters.
            base = (ndvi[ndvi.feature_date.dt.year.isin(baseline)]
                    .groupby(["ward_id", "_doy"])[col].mean()
                    .rename("ndvi_normal").reset_index())
            ndvi = ndvi.merge(base, on=["ward_id", "_doy"], how="left")
            ndvi["ndvi_anom"] = ndvi[col] - ndvi["ndvi_normal"]
            ndvi = ndvi.dropna(subset=["ndvi_anom"])
            if ndvi.empty:
                print(f"  {county}: no ward has a seasonal baseline, skipped")
                continue

            # The archive plus the live refresh's era5_land_daily_live.csv, if present.
            era_files = sorted(glob.glob(os.path.join(RAW, county, "era5_land_daily*.csv")))
            if not era_files:
                rows.append(abstain(county_wards, as_of, "B3", "ngao-rvf-stage1-2026.10",
                                    "stale: no ERA5-Land rainfall history for this county"))
                print(f"  {county}: no ERA5 rainfall history, abstained")
                continue
            rain = pd.concat([pd.read_csv(f) for f in era_files], ignore_index=True)
            datecol = next((c for c in ("feature_date", "date", "time")
                            if c in rain.columns), None)
            raincol = next((c for c in rain.columns
                            if "precip" in c.lower() or "rain" in c.lower()), None)
            if not datecol or not raincol:
                print(f"  {county}: ERA5 has no usable date/rain column, skipped")
                continue
            rain["feature_date"] = pd.to_datetime(rain[datecol])
            rain = (rain.dropna(subset=[raincol])
                        .drop_duplicates(["ward_id", "feature_date"], keep="last")
                        .sort_values(["ward_id", "feature_date"]))
            newest_rain = rain.feature_date.max()
            rain["rain_30d_mm"] = (rain.groupby("ward_id")[raincol]
                                      .transform(lambda s: s.rolling(30, min_periods=10)
                                                            .sum()))
            rain = rain[["ward_id", "feature_date", "rain_30d_mm"]].dropna()

            static_path = os.path.join(RAW, county, f"ngao_static_{county}.csv")
            static = pd.read_csv(static_path) if os.path.exists(static_path) else None

            out = R.rvf_risk(ndvi, rain, static=static)
            if out is None or out.empty:
                print(f"  {county}: rule produced nothing")
                continue
            out["feature_date"] = pd.to_datetime(out["feature_date"])
            latest = (out[out.feature_date <= as_of]
                      .sort_values("feature_date")
                      .groupby("ward_id", as_index=False).tail(1))
            if latest.empty:
                print(f"  {county}: nothing on or before {as_of.date()}")
                continue
            why = (stale_reason("era5", newest_rain, as_of)
                   or stale_reason("ndvi", ndvi_published, as_of))
            if why:
                rows.append(abstain(latest.ward_id, as_of, "B3",
                                    "ngao-rvf-stage1-2026.10", why))
                print(f"  {county}: {why}")
                continue

            prob = pd.to_numeric(latest.get("probability"), errors="coerce").fillna(0.0)
            # Capped at WATCH. See the docstring: ACT is unreachable from satellite alone.
            decision = np.where(prob >= 0.35, "WATCH", "NONE")
            rows.append(pd.DataFrame({
                "ward_id": latest.ward_id.values,
                "score_date": as_of.date().isoformat(),
                "alert_type": "B3",
                "raw_score": prob.values,
                "probability": prob.values,
                "decision": decision,
                "model_version": "ngao-rvf-stage1-2026.10",
                "confidence_pct": np.nan,
                "confidence_basis": "none: stage 1 of 2, no calibration",
                "abstain_reason": np.where(
                    prob >= 0.60,
                    "weather favours RVF but no confirmed livestock report; "
                    "vaccination cannot be advised on satellite data alone", None),
                "features_as_of": pd.to_datetime(latest.feature_date).dt.date.values,
            }))
            print(f"  {county}: {len(latest)} wards, "
                  f"{int((decision == 'WATCH').sum())} WATCH (capped, stage 1 only)")
        except Exception as exc:
            print(f"  {county}: {type(exc).__name__}: {exc}")
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_cholera(as_of: pd.Timestamp) -> pd.DataFrame:
    """C1: cholera conditions, from the artefact cholera_risk.py already wrote.

    The probability column is left EMPTY, deliberately, and that is the whole point of
    this alert type. C1 is a conditions index, not a calibrated probability, because the
    only outcome available is reported cases - and reported cases measure surveillance
    capacity as much as disease. Writing an index into a column called `probability`
    would let a reader treat "0.40" as "40 in 100", which it is not.

    `raw_score` carries the index. The reason string says what it means.
    """
    import cholera_risk as CR

    # Computed here, for this date. It used to re-read whichever artefact file was
    # newest, which on 22 Dec 2026 was still the one written on 15 Oct.
    # The rain term cannot be newer than the newest CHIRPS day on disk (final CHIRPS
    # lands about three weeks late), so the index is taken as of that day and says so.
    newest = CR.newest_rain_date()
    rain_as_of = min(as_of, newest) if newest is not None else as_of
    df = CR.expand_to_wards(CR.county_risk(rain_as_of))
    if df.empty:
        return pd.DataFrame()
    why = stale_reason("chirps", newest, as_of)
    if why:
        print(f"  {why}")
        return abstain(df.ward_id, as_of, "C1", "ngao-cholera-conditions-2026.10", why)

    print(f"  {len(df)} wards, rain term as of {rain_as_of.date()} "
          f"({df.county.nunique()} counties, county-level index spread over wards)")
    return pd.DataFrame({
        "ward_id": df.ward_id.values,
        "score_date": as_of.date().isoformat(),
        "alert_type": "C1",
        "raw_score": df.conditions_index.values,
        "probability": np.nan,            # not a probability; see the docstring
        "decision": df.decision.values,
        "model_version": "ngao-cholera-conditions-2026.10",
        "confidence_pct": np.nan,
        "confidence_basis": "none: uncalibrated index, county level",
        "abstain_reason": df.reason.values,
        "features_as_of": rain_as_of.date(),
    })


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=date.today().isoformat())
    a = ap.parse_args()
    as_of = pd.Timestamp(a.as_of)
    os.makedirs(OUT, exist_ok=True)

    print(f"scoring every ward as of {as_of.date()}\n")
    import train as T

    parts = []
    # Today's features, with no answers joined, shared by the trained models and rules.
    live = T.build_live_features(FARMER_COUNTY, as_of)
    print("A1, A2 trained models:")
    parts.append(score_farmer(as_of, live))
    print("B4 drought forecast and observed status:")
    parts.append(score_drought(as_of))
    print("A3, A4, B2 rules:")
    parts.append(score_rules(as_of, live))
    print("B1 river flooding (GloFAS ensemble):")
    parts.append(score_river(as_of))
    print("B3 Rift Valley fever, stage 1 only (capped at WATCH):")
    parts.append(score_rvf(as_of))
    print("C1 cholera conditions (uncalibrated index):")
    parts.append(score_cholera(as_of))

    scores = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    scores["is_replay"] = "N"
    scores["is_demo"] = "N"
    # Mapped on the alert type AS IT IS. No stripping of suffixes: every type states its
    # own evidence, and a type with no entry says so rather than borrowing a neighbour's.
    scores["validation"] = scores.alert_type.map(VALIDATION).fillna(
        "no measured result recorded for this alert type")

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
    held = scores[scores.decision == "ABSTAIN"]
    if not held.empty:
        print(f"\nABSTAIN: {len(held):,} rows refused to score, by reason:")
        print(held.groupby(["alert_type", "abstain_reason"]).size().to_string())


if __name__ == "__main__":
    main()
