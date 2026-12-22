"""Ward-day features and labels for the A1 (dry window) and A2 (heavy rain) models.

Two rules hold everywhere:

1. A feature may only use data that existed on the morning it is used. Scoring runs at
   09:00 EAT (06:00 UTC), so a row with available_ts after that is invisible that day.
2. "Recent rain" cannot come from CHIRPS in the live system: final CHIRPS lands weeks
   late. It comes from day-1 forecasts of earlier runs, which exist immediately. Training
   uses the same proxy so live and replay behave identically.

CHIRPS is used only for labels (what actually happened) and for climatology built from
training years.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DRY_DAY_MM = 2.0        # ward-average rain below this counts as a dry day (our choice)
DRY_RUN_DAYS = 3        # a dry window is 3+ consecutive dry days
DRY_HORIZON = 5         # ...starting within 5 days
HEAVY_MM = 20.0         # ETCCDI R20mm
HEAVY_HORIZON = 2       # within 48 h


# ----------------------------------------------------------------------- labels
# Missing rain is UNKNOWN, never "not dry" or "not heavy".
#
# Until 22 Dec 2026 both labels compared NaN rain with a threshold, which is False, so a
# day with no rain record counted as "not a dry day" and "not a heavy-rain day". Eight
# Uasin Gishu wards had no CHIRPS record at all (the local rasteriser found no pixel
# centre in them), so 11,168 of 43,276 training rows were fabricated "no" answers, their
# climatology came out as zero, and the sealed-holdout ROC-AUC read 0.916 for A1 where
# the 23 wards with real rain gave 0.783. Each label below is 1 if the record shows the
# event, 0 only if every day it depends on is known and shows no event, NaN otherwise.
def _any_known(cands: pd.DataFrame, hit) -> np.ndarray:
    return np.where(hit.any(axis=1), 1.0, np.where(cands.notna().all(axis=1), 0.0, np.nan))


def dry_window_label(rain: pd.Series) -> pd.Series:
    """1 when a run of DRY_RUN_DAYS dry days starts within the next DRY_HORIZON days."""
    dry = pd.Series(np.where(rain.isna(), np.nan, (rain < DRY_DAY_MM).astype(float)),
                    index=rain.index)
    # starts[i] is 1 when days i..i+2 are all dry, 0 when any of them is known wet
    win = pd.concat([dry.shift(-k) for k in range(DRY_RUN_DAYS)], axis=1)
    starts = pd.Series(np.where((win == 0).any(axis=1), 0.0,
                                np.where(win.notna().all(axis=1), 1.0, np.nan)),
                       index=rain.index)
    # the window may start on any of days t+1 .. t+DRY_HORIZON
    cands = pd.concat([starts.shift(-lead) for lead in range(1, DRY_HORIZON + 1)], axis=1)
    return pd.Series(_any_known(cands, cands == 1), index=rain.index)


def heavy_rain_label(rain: pd.Series) -> pd.Series:
    """1 when any of the next HEAVY_HORIZON days exceeds HEAVY_MM."""
    cands = pd.concat([rain.shift(-lead) for lead in range(1, HEAVY_HORIZON + 1)], axis=1)
    return pd.Series(_any_known(cands, cands > HEAVY_MM), index=rain.index)


def build_labels(chirps: pd.DataFrame) -> pd.DataFrame:
    """Labels per ward-day from observed CHIRPS rain. Answers only: never a feature."""
    df = chirps.sort_values(["ward_id", "feature_date"]).copy()
    parts = []
    for wid, g in df.groupby("ward_id", sort=False):
        g = g.set_index("feature_date")
        parts.append(
            pd.DataFrame(
                {
                    "ward_id": wid,
                    "feature_date": g.index,
                    "y_dry_window": dry_window_label(g.rain_mm).values,
                    "y_heavy_rain": heavy_rain_label(g.rain_mm).values,
                }
            )
        )
    out = pd.concat(parts, ignore_index=True)
    # The tail of each series has no future to look at. The two labels need different
    # amounts of it, so a row can be labelled for heavy rain while the dry window is
    # still unknown; keep such rows and let each model drop NaNs on its own target.
    return out.dropna(subset=["y_dry_window", "y_heavy_rain"], how="all")


# --------------------------------------------------------------------- features
def recent_rain_proxy(gfs: pd.DataFrame, windows=(3, 7, 14, 30)) -> pd.DataFrame:
    """Rain that already fell, as seen by earlier runs' day-1 forecasts.

    The day-1 forecast issued on day d describes day d, and was available that morning,
    so summing past issues gives a real-time stand-in for observed rain.
    """
    df = gfs.sort_values(["ward_id", "feature_date"])[["ward_id", "feature_date", "gfs_d1_mm"]]
    out = df.copy()
    g = out.groupby("ward_id").gfs_d1_mm
    for w in windows:
        # shift(1): today's own run describes today, which has not happened yet at 09:00
        out[f"recent_rain_{w}d_mm"] = g.transform(
            lambda s, w=w: s.shift(1).rolling(w, min_periods=max(2, w // 3)).sum()
        ).round(2)
    return out.drop(columns="gfs_d1_mm")


# --------------------------------------------------- published agronomic formulas
# Modified Henderson equation, ASABE Standard D245.6, coefficients for yellow dent maize.
# Grain left in open air gains or loses moisture until it settles at a level set by the
# air's temperature and humidity. That settling point is the equilibrium moisture
# content (EMC).
#
#     EMC_dry_basis = [ ln(1 - rh) / ( -K * (T + C) ) ] ^ (1 / N)
#
# with rh as a fraction, T in degrees C. Converted to the wet basis percentage that
# Kenyan grain standards and NCPB dryers actually quote.
HENDERSON_K = 8.6541e-5
HENDERSON_N = 1.8634
HENDERSON_C = 49.810

SAFE_STORAGE_PCT = 13.0        # KALRO advice; East African Standard limit is 13.5%
AW_MOULD_GROWTH = 0.80         # Aspergillus flavus starts growing (Toxins 2020)
AW_TOXIN = 0.85                # ...and starts producing aflatoxin


BAG_KG = 90.0                  # the bag Kenyan maize is traded in


def weight_after_drying(start_kg, start_moisture_pct, target_moisture_pct=None):
    """What a wet bag weighs once it is dry. Purdue Extension NCH-61.

        final = start x (100 - start_moisture) / (100 - target_moisture)

    It is a mass balance, not a model: the dry matter does not change, only the water
    around it. A 90 kg bag at 20% moisture becomes 82.8 kg at 13%, so 7.2 kg of water
    leaves.

    Two things this is needed for, and one it must never be used for.

    Needed: the drying FEE is charged per moisture point per bag, so a farmer being told
    to dry wants to know what it costs and what they will have left to sell. And dryer
    capacity is quoted in tonnes per hour of WET intake, so planning a run needs the
    water mass, not the grain mass.

    Never: as a saved-tonnage headline. The water was never maize. Counting removed water
    as "tonnes saved" would inflate the number by the exact amount of the thing we took
    out, which is the sort of arithmetic a pitch deck does and a service should not.
    """
    target = SAFE_STORAGE_PCT if target_moisture_pct is None else target_moisture_pct
    start = pd.to_numeric(start_moisture_pct, errors="coerce")
    tgt = pd.to_numeric(target, errors="coerce")
    kg = pd.to_numeric(start_kg, errors="coerce")
    # Drying cannot add water, and a target at or above the start is a no-op rather than
    # a negative weight.
    tgt = np.minimum(tgt, start)
    return kg * (100.0 - start) / (100.0 - tgt)


def water_removed_kg(start_kg, start_moisture_pct, target_moisture_pct=None):
    """How much water comes out. The number the dryer is actually sized against."""
    return (pd.to_numeric(start_kg, errors="coerce")
            - weight_after_drying(start_kg, start_moisture_pct, target_moisture_pct))


def moisture_points(start_moisture_pct, target_moisture_pct=None):
    """Percentage points of moisture removed, which is what NCPB charges per."""
    target = SAFE_STORAGE_PCT if target_moisture_pct is None else target_moisture_pct
    start = pd.to_numeric(start_moisture_pct, errors="coerce")
    return np.maximum(0.0, start - pd.to_numeric(target, errors="coerce"))


def equilibrium_moisture_pct(rh_pct, t_c):
    """Moisture maize settles at in given air, as a wet-basis percentage.

    This is what turns a weather forecast into a drying forecast. Three dry days in cool
    humid air may not dry maize at all; two warm dry days might. The farmer's decision
    depends on the moisture the grain can actually reach, not on the number of dry days.
    """
    rh = np.clip(pd.to_numeric(rh_pct, errors="coerce") / 100.0, 0.01, 0.99)
    t = pd.to_numeric(t_c, errors="coerce")
    inner = np.log(1 - rh) / (-HENDERSON_K * (t + HENDERSON_C))
    db = np.power(np.clip(inner, 1e-9, None), 1.0 / HENDERSON_N)   # PERCENT, dry basis
    # Dry basis is water as a share of dry matter; wet basis is water as a share of total
    # weight, which is what grain standards and dryers quote. db=14.3 -> wb=12.5.
    return (db / (100 + db) * 100).round(2)


def water_activity(rh_pct):
    """Moisture in the grain available to mould, 0 to 1.

    Grain in equilibrium with the surrounding air has a water activity equal to that
    air's relative humidity. Below 0.80 the mould cannot grow; above 0.85 it makes
    aflatoxin. These are the published thresholds, replacing a guessed humidity cut-off.
    """
    return (pd.to_numeric(rh_pct, errors="coerce") / 100.0).clip(0, 1).round(3)


def spi(rain: pd.Series, scale_days: int = 30) -> pd.Series:
    """Standardized Precipitation Index: how unusual this period's rain is.

    A gamma distribution is fitted to the ward's history of rainfall totals over the same
    window length, then this period's total is expressed as a standard normal score.
    Zero is normal, -1.5 is a dry year, +1.5 a wet one.

    Why the model needs it: a dry week in a drought year and a dry week in a flood year
    mean different things for harvest and for mould. Rolling rainfall alone cannot say
    which year it is in. Source: McKee, Doesken and Kleist 1993; WMO-No. 1090.
    """
    from scipy.stats import gamma, norm

    # scale_days = 1 means the series is already a rolling total (e.g. 30-day rainfall),
    # so it must not be summed again.
    totals = (
        rain if scale_days <= 1
        else rain.rolling(scale_days, min_periods=max(10, scale_days // 3)).sum()
    )
    vals = totals.dropna()
    if len(vals) < 50:
        return pd.Series(np.nan, index=rain.index)

    positive = vals[vals > 0]
    zero_fraction = 1 - len(positive) / len(vals)
    if len(positive) < 30:
        return pd.Series(np.nan, index=rain.index)

    shape, loc, scale = gamma.fit(positive, floc=0)
    cdf = zero_fraction + (1 - zero_fraction) * gamma.cdf(
        totals.clip(lower=0), shape, loc=loc, scale=scale
    )
    cdf = np.where(totals.isna(), np.nan, np.clip(cdf, 1e-6, 1 - 1e-6))
    return pd.Series(norm.ppf(cdf), index=rain.index).round(3)


def climatology(chirps: pd.DataFrame, train_years: list[int]) -> pd.DataFrame:
    """How often each event occurs in this ward in this week of year.

    This is the baseline every forecast must beat: "normal for this time of year". A
    model that cannot beat the calendar is not worth sending, so both labels get one.

    Built from training years only, so it carries no information about a test season.
    """
    df = chirps[chirps.feature_date.dt.year.isin(train_years)].copy()
    lab = build_labels(df)
    lab["week"] = lab.feature_date.dt.isocalendar().week.astype(int)
    g = lab.groupby(["ward_id", "week"])
    return (
        pd.concat([
            g.y_dry_window.mean().rename("clim_dry_window"),
            g.y_heavy_rain.mean().rename("clim_heavy_rain"),
        ], axis=1)
        .reset_index()
    )


# Kept for callers that only need the dry-window column.
def dry_window_climatology(chirps: pd.DataFrame, train_years: list[int]) -> pd.DataFrame:
    return climatology(chirps, train_years)[["ward_id", "week", "clim_dry_window"]]


def ndvi_anomaly_vci(ndvi: pd.DataFrame, baseline_years: range | list[int]) -> pd.DataFrame:
    """Add ndvi_anom, vci and vci3m to raw ward-mean NDVI composites.

    Baseline statistics are per ward and per composite day-of-year, computed from
    `baseline_years` only. For the Garissa 2006 replay that is 2000-2005, strictly
    before the outbreak, so the anomaly cannot have seen what it is meant to predict.

    VCI is Kogan's index as NDMA uses it: 100 * (ndvi - min) / (max - min).
    """
    df = ndvi.copy()
    df["doy"] = df.feature_date.dt.dayofyear
    years = list(baseline_years)

    base = df[df.feature_date.dt.year.isin(years)]
    stats = (
        base.groupby(["ward_id", "doy"]).ndvi.agg(["mean", "min", "max"]).reset_index()
    )
    df = df.merge(stats, on=["ward_id", "doy"], how="left")
    df["ndvi_anom"] = (df.ndvi - df["mean"]).round(4)
    span = (df["max"] - df["min"]).clip(lower=0.01)
    df["vci"] = ((df.ndvi - df["min"]) / span * 100).clip(0, 100).round(1)
    df = df.sort_values(["ward_id", "feature_date"])
    # VCI3M: a 3-month average, i.e. six 16-day composites, as NDMA reports it.
    df["vci3m"] = (
        df.groupby("ward_id").vci.transform(lambda s: s.rolling(6, min_periods=3).mean()).round(1)
    )
    return df.drop(columns=["mean", "min", "max", "doy"])


def forecast_agreement(gfs: pd.DataFrame, ecmwf: pd.DataFrame) -> pd.DataFrame:
    """Share of days 1-7 where GFS and ECMWF agree on wet (>=1 mm) vs dry.

    This is the real basis for abstaining, replacing the placeholder confidence that the
    demo load computed from the ward id.
    """
    if ecmwf is None or ecmwf.empty:
        return pd.DataFrame(columns=["ward_id", "feature_date", "ecmwf_agreement"])
    days = [f"d{k}" for k in range(1, 8)]
    m = gfs.merge(ecmwf, on=["ward_id", "feature_date"], suffixes=("", "_e"))
    agree = np.zeros(len(m))
    seen = np.zeros(len(m))
    for d in days:
        a, b = m.get(f"gfs_{d}_mm"), m.get(f"ecmwf_{d}_mm")
        if a is None or b is None:
            continue
        ok = a.notna() & b.notna()
        agree += ((a >= 1) == (b >= 1)).where(ok, False).astype(float)
        seen += ok.astype(float)
    out = m[["ward_id", "feature_date"]].copy()
    out["ecmwf_agreement"] = np.where(seen > 0, (agree / np.maximum(seen, 1)).round(3), np.nan)
    return out


def _lagged_ensemble(f: pd.DataFrame, members: int = 5) -> pd.DataFrame:
    """Turn successive GFS runs into a real forecast ensemble for A2's 48-hour window.

    A probability of heavy rain should be a counted frequency: run the forecast many
    times and see how many runs produce a storm. We have only the single deterministic
    GFS run, and the ensemble version (GEFS) is not in Earth Engine, so the model was
    inferring a probability from one forecast instead of counting one.

    But the same 48 hours has already been forecast several times, once by each of the
    previous runs. The window D+1 to D+2 appears as gfs_d2/gfs_d3 in the run issued on
    D, as gfs_d3/gfs_d4 in the run issued on D-1, and so on. Those are independent
    forecasts of the same two days, every one of them published on or before D, so using
    them leaks nothing. Treating them as ensemble members is lagged average forecasting
    (Hoffman and Kalnay 1983, Tellus 35A, 100-118), standard practice where a true
    ensemble is unavailable.

    Member m is the heaviest day in the window as the run m days older saw it.
    `ens_agree_gt20` is then a genuine count: the share of runs that expect a 20 mm day.
    `ens_sd_mm` is how much the runs disagree, which marks the forecasts to distrust.

    Measured on training seasons, A2 Brier skill +0.054 -> +0.085 and PR-AUC
    0.223 -> 0.262.
    """
    f = f.sort_values(["ward_id", "feature_date"]).copy()
    cols = []
    for m in range(members):
        lo, hi = f"gfs_d{m + 2}_mm", f"gfs_d{m + 3}_mm"
        if lo not in f.columns or hi not in f.columns:
            break
        name = f"ens_member_{m}_mm"
        f[name] = f[[lo, hi]].max(axis=1).groupby(f["ward_id"]).shift(m)
        cols.append(name)

    if not cols:
        return f
    block = f[cols]
    counted = block.notna().sum(axis=1)
    f["ens_agree_gt20"] = (block > HEAVY_MM).sum(axis=1) / counted.replace(0, np.nan)
    f["ens_sd_mm"] = block.std(axis=1)
    f["ens_n"] = counted
    return f


def build_features(
    gfs: pd.DataFrame,
    chirps: pd.DataFrame,
    train_years: list[int],
    era5: pd.DataFrame | None = None,
    ndvi: pd.DataFrame | None = None,
    ecmwf: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """One row per ward-day: forecasts, recent-rain proxy, ground state, seasonality."""
    f = gfs.copy()
    f["week"] = f.feature_date.dt.isocalendar().week.astype(int)
    f["doy"] = f.feature_date.dt.dayofyear

    f = f.merge(recent_rain_proxy(gfs), on=["ward_id", "feature_date"], how="left")
    f = f.merge(climatology(chirps, train_years), on=["ward_id", "week"], how="left")

    agree = forecast_agreement(gfs, ecmwf)
    if not agree.empty:
        f = f.merge(agree, on=["ward_id", "feature_date"], how="left")
    else:
        f["ecmwf_agreement"] = np.nan

    if era5 is not None and not era5.empty:
        e = era5.copy()
        # Open-Meteo's ERA5-Land copy lags about 5 days.
        e["available_date"] = e.feature_date + pd.Timedelta(days=5)
        f = _asof_join(f, e, ["soil_moist_top", "soil_moist_root", "rh_mean_pct", "t2m_mean_c"])

    if ndvi is not None and not ndvi.empty:
        n = ndvi.copy()
        if "available_date" not in n:
            n["available_date"] = n.feature_date + pd.Timedelta(days=23)
        f = _asof_join(f, n, [c for c in ("ndvi", "ndvi_anom", "vci") if c in n])

    f["fc_total_7d_mm"] = f[[f"gfs_d{k}_mm" for k in range(1, 8)]].sum(axis=1, min_count=1)
    f["fc_max_2d_mm"] = f[["gfs_d1_mm", "gfs_d2_mm"]].max(axis=1)

    # ---------------------------------------------------------------- A2's 48 hours
    # gfs_d1_mm on the row issued on day D describes day D itself (checked against
    # observed rain: correlation 0.381 at lag 0, 0.276 at lag 1). The A2 label looks at
    # the next HEAVY_HORIZON days, so the window the alert is actually about is D+1 and
    # D+2, which are gfs_d2_mm and gfs_d3_mm.
    f["fc_total_48h_mm"] = f[["gfs_d2_mm", "gfs_d3_mm"]].sum(axis=1, min_count=1)
    f["log_fc_total_48h_mm"] = np.log1p(f["fc_total_48h_mm"].clip(lower=0))

    f = _lagged_ensemble(f)
    f["fc_dry_days_7"] = (
        f[[f"gfs_d{k}_mm" for k in range(1, 8)]] < DRY_DAY_MM
    ).sum(axis=1)

    # --- published agronomic formulas, turned into model inputs ---------------
    if "rh_mean_pct" in f and "t2m_mean_c" in f:
        # What moisture the maize can actually reach in today's air (ASABE D245.6).
        f["emc_pct"] = equilibrium_moisture_pct(f.rh_mean_pct, f.t2m_mean_c)
        # Headroom to safe storage: positive means the air can dry grain to 13%.
        f["emc_gap_to_safe"] = (SAFE_STORAGE_PCT - f.emc_pct).round(2)
        # Mould physics (Toxins 2020), replacing a guessed humidity cut-off.
        f["water_activity"] = water_activity(f.rh_mean_pct)
        f["aw_above_toxin"] = (f.water_activity >= AW_TOXIN).astype(float)

    # Is this a wet year or a dry year? (McKee et al.; WMO-No. 1090)
    if "recent_rain_30d_mm" in f:
        f = f.sort_values(["ward_id", "feature_date"]).reset_index(drop=True)
        parts = []
        for _, g in f.groupby("ward_id", sort=False):
            parts.append(spi(g.recent_rain_30d_mm.fillna(0), scale_days=1))
        f["spi_30d"] = pd.concat(parts).reindex(f.index)

    return f


def _asof_join(left: pd.DataFrame, right: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Attach the newest value of `right` that was already available on each feature day."""
    r = right[["ward_id", "available_date", *cols]].sort_values("available_date")
    l = left.sort_values("feature_date")
    out = pd.merge_asof(
        l, r, left_on="feature_date", right_on="available_date", by="ward_id",
        direction="backward",
    )
    return out.drop(columns=[c for c in ("available_date_y", "available_date") if c in out])


def assert_no_leakage(df: pd.DataFrame, as_of_col="feature_date", avail_col="available_date"):
    """Fail loudly if any row claims to have been known before it existed."""
    if avail_col not in df:
        return
    bad = df[pd.to_datetime(df[avail_col]) > pd.to_datetime(df[as_of_col])]
    if len(bad):
        raise AssertionError(f"{len(bad)} rows use data not yet available on feature_date")
