"""Rule-based hazard scores: B3 Rift Valley fever, A3 aflatoxin, A4/B2 floods, B1 river.

These are formulas from published sources, not trained models. Each returns a 0-1 score
per ward-day plus the reason it fired, so the dashboard can show why.

Sources
-------
B3  Anyamba et al. 2002 / 2009 (PNAS): Rift Valley fever outbreaks follow weeks of rain
    well above normal, then vegetation that stays well above normal (+0.1 NDVI anomaly
    over a 3-month window). This gave 2-6 weeks' warning of the 2006-07 outbreak.
A3  Temba et al. 2021 and the Toxins 2020 review: Aspergillus flavus grows above about
    0.80 water activity and makes toxin above ~0.85, fastest near 30-35 C. Risk is a
    class, never a predicted ppb.
A4  HAND (Nobre et al. 2011): ground under 5 m above the nearest drainage floods first.
B1  GloFAS flags a point when more than 30% of ensemble members pass the 5-year level.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# B3 thresholds (Anyamba). Frozen before the replay runs; see seasons.freeze().
RVF_NDVI_ANOM = 0.10          # persistent positive anomaly
RVF_NDVI_WEEKS = 3            # composites it must hold for (~6-7 weeks)
RVF_RAIN_RATIO = 1.5          # 30-day rain at least 1.5x the ward's normal
RVF_ACT = 0.60
RVF_WATCH = 0.35
RAIN_LAG_DAYS = 21            # final CHIRPS is published about three weeks late
HABITAT_FLOOR = 0.0           # habitat multiplies directly: no low ground, no outbreak
# Weights: rain alone can reach WATCH (vets), rain + persistent greenness reaches ACT.
RVF_W_VEG = 0.55
RVF_W_RAIN = 0.45

# Stage two of B3. A weather signal alone cannot reach ACT: it needs a livestock
# syndromic report in the ward, which is what actually precedes human cases. In 2018
# that signal led the index case by about a week, while the weather signal trailed it by
# a week. The window is how stale a report may be and still count.
SYNDROMIC_MIN_REPORTS = 1
SYNDROMIC_WINDOW_DAYS = 21

AFLA_RH = 85.0                # humidity that keeps grain above safe water activity
AFLA_T_LO, AFLA_T_HI = 25.0, 37.0

FLOOD_HAND_M = 5.0
# Depth in a single 6-hour bucket at which runoff dominates infiltration. B2 only.
FLASH_6H_MM = 40.0
GLOFAS_MEMBER_SHARE = 0.30
# B1 WATCH level, as a fraction of the 5-year return level. Chosen by measuring how
# many days the Tana sits at each fraction before crossing: see river_flood_risk.
RIVER_WATCH_FRACTION = 0.70


def habitat_amplifier(static: pd.DataFrame, flooded: pd.DataFrame | None = None) -> pd.DataFrame:
    """How much a ward can breed Rift Valley fever mosquitoes, from terrain alone.

    Rain and greenness say conditions are right *somewhere in the region*; they cannot
    say where. The virus comes from Aedes eggs lying dormant in shallow depressions
    (dambos) that hatch when those depressions flood. So risk concentrates where water
    collects and stands.

    Built only from terrain, water history and observed flooding, never from where cases
    occurred: using the 2006 case map to predict 2006 would be circular.

      frac_hand_lt5m        share of the ward within 5 m of the nearest drainage
      water_occurrence_pct  how often satellites see standing water there
      flooded_frac          share of the ward that actually went under water this season,
                            from MODIS reflectance (see pipelines/04_ee_export.py).
                            Radar only starts in 2014 and no prepared product covers the
                            2006 Horn of Africa floods, so this is computed directly.

    Observed flooding is weighted highest when present: eggs hatch when depressions
    actually flood, so where the water went beats where it could have gone.

    Returns a 0-1 multiplier per ward. A ward with no low ground cannot be a breeding
    site however green it turns.
    """
    s = static.copy()
    low = s.get("frac_hand_lt5m", pd.Series(0.0, index=s.index)).fillna(0).clip(0, 1)
    water = s.get("water_occurrence_pct", pd.Series(0.0, index=s.index)).fillna(0)
    # Standing water saturates fast: a few percent of a ward is already plenty of habitat.
    water_term = (water / 2.0).clip(0, 1)

    if flooded is not None and not flooded.empty:
        s = s.merge(flooded[["ward_id", "flooded_frac"]], on="ward_id", how="left")
        # A fifth of a ward under water is already saturating for breeding habitat.
        flood_term = (s.flooded_frac.fillna(0) / 0.20).clip(0, 1)
        s["habitat"] = (0.50 * flood_term + 0.35 * low + 0.15 * water_term).round(4)
    else:
        s["habitat"] = (0.75 * low + 0.25 * water_term).round(4)
    return s[["ward_id", "habitat"]]


def rvf_risk(
    ndvi: pd.DataFrame,
    rain_30d: pd.DataFrame,
    rain_normal_30d: pd.DataFrame | None = None,
    static: pd.DataFrame | None = None,
    flooded: pd.DataFrame | None = None,
    rain_lag_days: int = RAIN_LAG_DAYS,
    syndromic: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """B3: Rift Valley fever risk per ward per composite date, in two stages.

    Three things must line up, which is what makes this a rule about an outbreak rather
    than a greenness detector:

      1. rain well above normal, which fills the depressions;
      2. vegetation that then *stays* above normal, which means the water persisted;
      3. ward terrain that can hold water at all (the habitat amplifier).

    Rainfall is used only once it would really have been in hand: final CHIRPS lands
    about three weeks late, so `rain_lag_days` shifts it. Ignoring that lag makes the
    warning look earlier than it could ever be.
    """
    df = ndvi.sort_values(["ward_id", "feature_date"]).copy()

    # How long has the anomaly been positive and large?
    over = (df.ndvi_anom >= RVF_NDVI_ANOM).astype(int)
    df["anom_run"] = over.groupby(df.ward_id).transform(
        lambda s: s.rolling(RVF_NDVI_WEEKS, min_periods=1).sum()
    )
    df["veg_signal"] = (df.anom_run >= RVF_NDVI_WEEKS).astype(float)

    # Rain is readable only after the CHIRPS publication lag, so shift its usable date
    # forward and then take the newest value that had already arrived.
    r = rain_30d[["ward_id", "feature_date", "rain_30d_mm"]].copy()
    r["rain_available"] = r.feature_date + pd.Timedelta(days=rain_lag_days)
    r = r.drop(columns="feature_date").sort_values("rain_available")
    df = pd.merge_asof(
        df.sort_values("feature_date"), r,
        left_on="feature_date", right_on="rain_available", by="ward_id",
        direction="backward", tolerance=pd.Timedelta(days=45),
    )

    if rain_normal_30d is not None:
        df = df.merge(rain_normal_30d, on=["ward_id", "month"], how="left") \
            if "month" in df else df
    if "rain_normal_30d_mm" in df:
        ratio = df.rain_30d_mm / df.rain_normal_30d_mm.replace(0, np.nan)
    else:
        # Fall back to the ward's own long-run average 30-day total.
        ward_mean = df.groupby("ward_id").rain_30d_mm.transform("mean")
        ratio = df.rain_30d_mm / ward_mean.replace(0, np.nan)
    df["rain_ratio"] = ratio.round(2)
    df["rain_signal"] = (df.rain_ratio >= RVF_RAIN_RATIO).astype(float)

    # Habitat: how much of this ward can actually hold water and hatch eggs.
    if static is not None and not static.empty:
        df = df.merge(habitat_amplifier(static, flooded), on="ward_id", how="left")
    if "habitat" not in df:
        df["habitat"] = 1.0
    df["habitat"] = df["habitat"].fillna(df["habitat"].median())

    # Rescale habitat so the best-suited ward is not itself penalised. Without this the
    # multiplier drags every score down and the thresholds silently mean something else.
    hab_max = float(df["habitat"].max()) or 1.0
    df["habitat_scaled"] = (
        HABITAT_FLOOR + (1 - HABITAT_FLOOR) * (df["habitat"] / hab_max)
    ).clip(0, 1).round(4)

    anom_strength = (df.ndvi_anom / (RVF_NDVI_ANOM * 2)).clip(0, 1).fillna(0)
    rain_strength = ((df.rain_ratio - 1) / (RVF_RAIN_RATIO - 1)).clip(0, 1).fillna(0)

    # Two stages, as the blueprint specifies: vets see a Watch before herders get an Act,
    # because missing an outbreak costs far more than a wasted vet visit.
    #   rain alone          -> enough to reach Watch (weeks of above-normal rain)
    #   rain + persistent greenness -> Act, "vaccinate now"
    # Weather opens the window; habitat decides whether this ward can use it. Multiplying
    # is the point: no low ground, no outbreak, however green it gets.
    weather = (
        RVF_W_VEG * df.veg_signal * anom_strength
        + RVF_W_RAIN * df.rain_signal * rain_strength
    )
    df["weather_score"] = weather.round(4)
    df["probability"] = (weather * df.habitat_scaled).round(4)

    # ------------------------------------------------------------------ the two stages
    #
    # The 2018 Wajir test (see artifacts/RVF_2018_RESULT.md) showed what this rule can
    # and cannot do. It put the outbreak county highest of five, but it reached ACT one
    # day before the first human case, seven days AFTER herders were already reporting
    # abortions, and two case-free counties reached ACT sixteen days earlier.
    #
    # Researching how Kenya actually works explains all three at once. The Directorate
    # of Veterinary Services activated its community syndromic surveillance system in
    # early May 2018 *because rainfall reports indicated flooding risk* - which is
    # exactly what this rule computes. So the weather signal is the right trigger to
    # SWITCH SURVEILLANCE ON, and the wrong trigger to tell a herder to vaccinate. Used
    # as the latter it is regionally broad (correct for suitability, wrong for an
    # outbreak) and arrives too late to act on.
    #
    # So the stages are now separated by what the evidence supports, not by score alone:
    #
    #   SURVEILLANCE  weather and habitat only. Addressed to vets and DVS: start
    #                 watching these wards. Weeks of lead time, and firing across a
    #                 region is correct here, because suitability IS regional.
    #   ACT           requires a livestock syndromic report - abortions or deaths of
    #                 young animals - in the ward. Addressed to herders: vaccinate now.
    #                 Locally precise, days of lead time.
    #
    # Without syndromic reports the rule cannot reach ACT at all, and says so. That is
    # the honest position: the 2018 abortion signal led the human index case by about a
    # week, so this stage is where the usable warning lives, and we do not have the feed
    # yet. `syndromic` is an optional frame of ward_id / report_date / reports.
    df["weather_stage"] = np.where(
        df.probability >= RVF_ACT, "SURVEILLANCE_HIGH",
        np.where(df.probability >= RVF_WATCH, "SURVEILLANCE", "NONE"),
    )

    if syndromic is not None and not syndromic.empty:
        sy = syndromic[["ward_id", "report_date", "reports"]].copy()
        sy["report_date"] = pd.to_datetime(sy["report_date"])
        sy = sy.sort_values("report_date")
        df = pd.merge_asof(
            df.sort_values("available_date"), sy,
            left_on="available_date", right_on="report_date", by="ward_id",
            direction="backward", tolerance=pd.Timedelta(days=SYNDROMIC_WINDOW_DAYS),
        )
        df["syndromic_reports"] = df["reports"].fillna(0)
        df = df.drop(columns=[c for c in ("reports", "report_date") if c in df])
    else:
        df["syndromic_reports"] = np.nan

    has_reports = df["syndromic_reports"].fillna(0) >= SYNDROMIC_MIN_REPORTS
    df["decision"] = np.where(
        (df.weather_stage != "NONE") & has_reports, "ACT",
        np.where(df.weather_stage == "NONE", "NONE", "WATCH"),
    )
    df["stage"] = np.where(
        df.decision.eq("ACT"), "2_outbreak_starting",
        np.where(df.decision.eq("WATCH"), "1_conditions_suitable", "0_none"),
    )
    df["audience"] = np.where(
        df.decision.eq("ACT"), "herder,vet",
        np.where(df.decision.eq("WATCH"), "vet,dvs", ""),
    )
    weather_reason = np.where(
        df.veg_signal.eq(1) & df.rain_signal.eq(1),
        "rain well above normal, then vegetation above normal for 3 composites",
        np.where(df.veg_signal.eq(1), "vegetation above normal, rain near normal",
                 np.where(df.rain_signal.eq(1), "rain above normal, vegetation not yet", "")),
    )
    df["reason"] = np.where(
        df.decision.eq("ACT"),
        weather_reason + "; livestock abortions or young-animal deaths reported here",
        np.where(df.decision.eq("WATCH"),
                 weather_reason + "; conditions suitable - start surveillance, no "
                 "livestock reports yet",
                 ""),
    )
    df["alert_type"] = "B3"
    return df[[
        "ward_id", "feature_date", "available_date", "ndvi", "ndvi_anom", "rain_30d_mm",
        "rain_ratio", "veg_signal", "rain_signal", "habitat", "habitat_scaled", "weather_score",
        "probability", "weather_stage", "syndromic_reports", "stage", "audience",
        "decision", "reason", "alert_type",
    ]]


def aflatoxin_risk(df: pd.DataFrame) -> pd.DataFrame:
    """A3/C3: storage-stage aflatoxin risk class from humidity, warmth and harvest rain.

    A risk class, never a ppb figure: no published model predicts a level from weather
    alone, and claiming one would be dishonest.
    """
    out = df[["ward_id", "feature_date"]].copy()
    rh = df.get("rh_mean_pct", pd.Series(np.nan, index=df.index))
    t = df.get("t2m_mean_c", pd.Series(np.nan, index=df.index))
    rain3 = df.get("recent_rain_3d_mm", pd.Series(0.0, index=df.index)).fillna(0)
    fc2 = df.get("fc_max_2d_mm", pd.Series(0.0, index=df.index)).fillna(0)

    damp = ((rh - 60) / (AFLA_RH - 60)).clip(0, 1).fillna(0)
    warm = (((t - AFLA_T_LO) / (AFLA_T_HI - AFLA_T_LO)).clip(0, 1)).fillna(0)
    wet_grain = ((rain3 / 20).clip(0, 1) * 0.6 + (fc2 / 20).clip(0, 1) * 0.4)

    out["probability"] = (0.45 * damp + 0.25 * warm + 0.30 * wet_grain).round(4)
    out["decision"] = np.where(
        out.probability >= 0.60, "ACT", np.where(out.probability >= 0.35, "WATCH", "NONE")
    )
    out["reason"] = "damp, warm storage conditions after rain at harvest"
    out["alert_type"] = "A3"
    return out


def flood_susceptibility(static: pd.DataFrame) -> pd.Series:
    """Which wards flood, from where water has actually stood for the last forty years.

    This replaces height above nearest drainage (MERIT Hydro `frac_hand_lt5m`), which
    does not work in flat northern Kenya. Checked against the flood extent measured from
    MODIS for the Oct-Dec 2006 Horn of Africa floods, over 140 wards in Garissa, Wajir,
    Mandera, Tana River and Kilifi:

        term                           rank corr with 2006 flooded share
        frac_hand_lt5m  (was used)                 -0.272
        JRC water occurrence (now used)            +0.328

    The twenty wards `frac_hand_lt5m` called most flood-prone had a mean flooded share
    of 17.5%, against an all-ward average of 18.5%: the old term ranked wards slightly
    worse than picking them at random, and with the wrong sign. The reason is that it is
    saturated. Half of this terrain sits within five metres of a drainage line (median
    0.72, and 32 of 140 wards above 0.95), so the term says "everywhere is low-lying"
    and carries almost no information to tell wards apart.

    JRC Global Surface Water records how often each pixel was under water between 1984
    and 2021, which marks the channels, pans and depressions that actually fill. Its top
    twenty wards had a mean flooded share of 25.1%.

    Honest limit: these terms were chosen after looking at the 2006 extent, so 2006 is a
    consistency check and not an independent test of the rule.
    """
    s = static.set_index("ward_id") if "ward_id" in static.columns else static
    occ = s.get("water_occurrence_pct", pd.Series(dtype=float)).clip(0, 20) / 20
    often = s.get("frac_often_water", pd.Series(dtype=float)).clip(0, 0.2) / 0.2
    return (0.5 * occ.fillna(0) + 0.5 * often.fillna(0)).clip(0, 1)


def flood_risk(df: pd.DataFrame, static: pd.DataFrame, cropland_only: bool) -> pd.DataFrame:
    """A4 (cropland) and B2 (all land): rain onto saturated, flood-prone ground."""
    out = df[["ward_id", "feature_date"]].copy()
    s = static.set_index("ward_id")
    low = out.ward_id.map(flood_susceptibility(static)).fillna(0)
    crop = out.ward_id.map(s.get("frac_cropland", pd.Series(dtype=float))).fillna(0)

    # The window is the next three days. gfs_d1 describes the issue day itself, so the
    # forecast days are d2, d3 and d4 (see features._lagged_ensemble).
    fc3 = df[[c for c in ("gfs_d2_mm", "gfs_d3_mm", "gfs_d4_mm") if c in df]].sum(
        axis=1, min_count=1
    ).fillna(0)
    wet = df.get("soil_moist_top", pd.Series(np.nan, index=df.index)).fillna(0.25)

    # B2 is a flash flood, which is an intensity event, not a volume event. A daily
    # total cannot tell 60 mm spread over 24 hours (soaks in) from 60 mm in one 6-hour
    # burst (runs off, fills a seasonal channel), and the blueprint asks B2 for "flash
    # flood within 2 days". So where the 6-hourly peak is available, B2 is driven by
    # the heaviest single 6-hour bucket in the next two days instead of a 3-day sum.
    #
    # A4 keeps the 3-day total on purpose. Cropland flooding IS a volume problem: a
    # field goes under because enough water arrived over several days onto ground that
    # was already wet.
    peak_cols = [c for c in ("gfs_d2_max6h_mm", "gfs_d3_max6h_mm") if c in df]
    peak6h = df[peak_cols].max(axis=1) if peak_cols else pd.Series(np.nan, index=df.index)
    has_peak = peak6h.notna()

    if cropland_only or not has_peak.any():
        rain_term = (fc3 / 80).clip(0, 1)
        rain_basis = "3-day forecast total"
    else:
        # FLASH_6H_MM is the 6-hour depth at which runoff dominates infiltration on the
        # dry, crusted soils of northern Kenya. Set from the rule's own 60 mm/day
        # starting point, concentrated into one bucket.
        rain_term = (peak6h.fillna(fc3 / 3) / FLASH_6H_MM).clip(0, 1)
        rain_basis = "heaviest 6-hour forecast bucket in the next 2 days"

    p = (
        rain_term * 0.5
        + (wet / 0.45).clip(0, 1) * 0.25
        + low.clip(0, 1) * 0.25
    )
    if cropland_only:
        p = p * (0.5 + 0.5 * crop.clip(0, 1))    # only matters where there are crops
    out["probability"] = p.round(4)
    out["decision"] = np.where(
        out.probability >= 0.60, "ACT", np.where(out.probability >= 0.35, "WATCH", "NONE")
    )
    out["alert_type"] = "A4" if cropland_only else "B2"
    out["rain_basis"] = rain_basis
    out["reason"] = (
        "heavy rain forecast onto wet, flood-prone ground"
        if cropland_only else
        f"intense rain forecast onto wet, flood-prone ground ({rain_basis})"
    )
    return out


def river_flood_risk(ensemble: pd.DataFrame, return_level_5yr: float) -> pd.DataFrame:
    """B1: GloFAS's own ACT rule, plus a rising-river WATCH with measured lead time.

    ACT is GloFAS's own flagging rule: more than 30% of ensemble members above the
    5-year return level.

    WATCH is new, and it exists because the ACT rule alone gives almost no warning. The
    GloFAS reanalysis of the Tana at Garissa, 1997-2007, was checked for how long the
    river sits at a given fraction of its 5-year level BEFORE crossing it. Four
    exceedance episodes, lead time in days:

        fraction of RL5     1998-01   1998-02   1998-05   2003-05   median
        50%                      57        60        60         7       58
        70%                      54        35        60         5       45
        80%                       3        32         3         3        3

    At 80% the river gives three days in three of the four episodes: too late to move
    families and herds off a flood plain. At 70% the median is about 45 days, and the
    worst case is 5 days. So WATCH is set at RIVER_WATCH_FRACTION = 0.70 of the 5-year
    level, which buys weeks in a slow El Nino flood and still fires in a flashy one.

    Honest limits. This measures the lead time the RIVER provides, not the lead time a
    FORECAST provides: it asks how long the water was already high, using observed
    discharge. Testing the ensemble's own lead time needs GloFAS reforecasts from the
    Copernicus CDS archive, which needs an API key we do not have. And the 2003 episode
    has no event record, so it is either an undocumented flood or a false alarm.
    """
    members = [c for c in ensemble.columns if c.startswith("river_discharge_member")]
    if not members:
        return pd.DataFrame()
    share = (ensemble[members] > return_level_5yr).mean(axis=1)
    rising = (ensemble[members] > return_level_5yr * RIVER_WATCH_FRACTION).mean(axis=1)

    out = ensemble[["ward_id"]].copy()
    out["feature_date"] = pd.to_datetime(ensemble["time"])
    out["probability"] = share.round(4)
    out["probability_watch"] = rising.round(4)
    out["decision"] = np.where(
        share > GLOFAS_MEMBER_SHARE, "ACT",
        np.where(rising > GLOFAS_MEMBER_SHARE, "WATCH", "NONE"),
    )
    out["reason"] = np.where(
        share > GLOFAS_MEMBER_SHARE,
        (share * 100).round(0).astype(int).astype(str)
        + "% of forecast members above the 5-year flood level",
        np.where(
            rising > GLOFAS_MEMBER_SHARE,
            (rising * 100).round(0).astype(int).astype(str)
            + "% of members above 70% of the 5-year level: river rising, "
            "median 45 days of lead in past episodes",
            "",
        ),
    )
    out["alert_type"] = "B1"
    return out
