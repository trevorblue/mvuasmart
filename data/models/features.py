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
def dry_window_label(rain: pd.Series) -> pd.Series:
    """True when a run of DRY_RUN_DAYS dry days starts within the next DRY_HORIZON days."""
    dry = (rain < DRY_DAY_MM).astype(float)
    # starts[i] is True when days i..i+2 are all dry
    starts = dry.copy()
    for k in range(1, DRY_RUN_DAYS):
        starts = starts * dry.shift(-k)
    # the window may start on any of days t+1 .. t+DRY_HORIZON
    out = pd.Series(0.0, index=rain.index)
    for lead in range(1, DRY_HORIZON + 1):
        out = np.maximum(out, starts.shift(-lead))
    return pd.Series(out, index=rain.index)


def heavy_rain_label(rain: pd.Series) -> pd.Series:
    """True when any of the next HEAVY_HORIZON days exceeds HEAVY_MM."""
    out = pd.Series(0.0, index=rain.index)
    for lead in range(1, HEAVY_HORIZON + 1):
        out = np.maximum(out, (rain.shift(-lead) > HEAVY_MM).astype(float))
    return pd.Series(out, index=rain.index)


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


def dry_window_climatology(chirps: pd.DataFrame, train_years: list[int]) -> pd.DataFrame:
    """How often a dry window occurs in this ward in this week of year.

    Built from training years only, so it carries no information about a test season.
    """
    df = chirps[chirps.feature_date.dt.year.isin(train_years)].copy()
    lab = build_labels(df)
    lab["week"] = lab.feature_date.dt.isocalendar().week.astype(int)
    return (
        lab.groupby(["ward_id", "week"]).y_dry_window.mean()
        .rename("clim_dry_window").reset_index()
    )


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
    f = f.merge(dry_window_climatology(chirps, train_years), on=["ward_id", "week"], how="left")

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
    f["fc_dry_days_7"] = (
        f[[f"gfs_d{k}_mm" for k in range(1, 8)]] < DRY_DAY_MM
    ).sum(axis=1)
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
