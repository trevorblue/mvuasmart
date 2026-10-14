"""Tests for labels, the recent-rain proxy and the holdout vault.

These are the tests the blueprint asks for before any model is trained: if a label or a
feature can see the future, the build must fail.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import features as F           # noqa: E402
import seasons as S            # noqa: E402


def rain_frame(values, ward_id=27001, start="2021-10-01"):
    dates = pd.date_range(start, periods=len(values))
    return pd.DataFrame({"ward_id": ward_id, "feature_date": dates, "rain_mm": values})


# ------------------------------------------------------------------- labels
def test_dry_window_true_when_three_dry_days_start_tomorrow():
    # day 0 wet, then three dry days
    lab = F.build_labels(rain_frame([30.0, 0.0, 0.1, 0.5, 25.0, 25.0, 25.0, 25.0]))
    assert lab.loc[lab.feature_date == pd.Timestamp("2021-10-01"), "y_dry_window"].iloc[0] == 1


def test_dry_window_false_when_only_two_dry_days():
    lab = F.build_labels(rain_frame([30.0, 0.0, 0.1, 25.0, 25.0, 25.0, 25.0, 25.0]))
    assert lab.loc[lab.feature_date == pd.Timestamp("2021-10-01"), "y_dry_window"].iloc[0] == 0


def test_dry_window_ignores_a_window_beyond_the_horizon():
    # dry run starts on day 7, past the 5-day horizon
    vals = [30.0] * 7 + [0.0, 0.0, 0.0]
    lab = F.build_labels(rain_frame(vals))
    assert lab.loc[lab.feature_date == pd.Timestamp("2021-10-01"), "y_dry_window"].iloc[0] == 0


def test_heavy_rain_label_uses_only_the_next_two_days():
    lab = F.build_labels(rain_frame([0.0, 0.0, 25.0, 0.0, 0.0, 0.0]))
    row = lab.set_index("feature_date").y_heavy_rain
    assert row[pd.Timestamp("2021-10-01")] == 1     # 25 mm falls on day 2
    assert row[pd.Timestamp("2021-10-02")] == 1     # 25 mm falls on day 1
    assert row[pd.Timestamp("2021-10-03")] == 0     # nothing in the following 48 h


def test_labels_never_describe_the_day_itself():
    # 100 mm today, nothing after: today must not be labelled heavy
    lab = F.build_labels(rain_frame([100.0, 0.0, 0.0, 0.0]))
    assert lab.set_index("feature_date").y_heavy_rain[pd.Timestamp("2021-10-01")] == 0


# ------------------------------------------------- recent rain proxy (no leakage)
def test_recent_rain_excludes_todays_own_forecast():
    gfs = pd.DataFrame({
        "ward_id": 27001,
        "feature_date": pd.date_range("2021-10-01", periods=10),
        "gfs_d1_mm": [5.0] * 9 + [999.0],
    })
    out = F.recent_rain_proxy(gfs, windows=(3,))
    last = out.sort_values("feature_date").iloc[-1]
    # the 999 mm issued today must not appear in today's own recent-rain sum
    assert last.recent_rain_3d_mm == 15.0


# --------------------------------------------------------------- leakage guard
def test_assert_no_leakage_rejects_future_data():
    df = pd.DataFrame({
        "feature_date": [pd.Timestamp("2021-10-01")],
        "available_date": [pd.Timestamp("2021-10-02")],
    })
    with pytest.raises(AssertionError):
        F.assert_no_leakage(df)


def test_assert_no_leakage_accepts_same_day_data():
    df = pd.DataFrame({
        "feature_date": [pd.Timestamp("2021-10-01")],
        "available_date": [pd.Timestamp("2021-10-01")],
    })
    F.assert_no_leakage(df)


# --------------------------------------------------------------- season blocks
def test_season_block_starts_in_july():
    assert S.season_block("2019-06-30") == 2018
    assert S.season_block("2019-07-01") == 2019
    assert S.season_block("2020-01-15") == 2019      # the Oct-Jan harvest stays together


def test_test_seasons_are_holdout_and_baseline_years_are_not():
    assert S.split_of("uasin_gishu", "2021-11-01") == "holdout"
    assert S.split_of("uasin_gishu", "2019-11-01") == "holdout"
    assert S.split_of("uasin_gishu", "2020-11-01") == "calibration"
    assert S.split_of("uasin_gishu", "2018-11-01") == "train"
    assert S.split_of("garissa", "2006-11-30") == "holdout"


def test_holdout_is_sealed_against_training():
    df = pd.DataFrame({"split": ["holdout"], "x": [1]})
    with pytest.raises(S.SealedHoldout):
        S.open_split(df, "holdout", "train")


def test_calibration_is_sealed_against_training():
    df = pd.DataFrame({"split": ["calibration"], "x": [1]})
    with pytest.raises(S.SealedHoldout):
        S.open_split(df, "calibration", "train")


def test_replay_may_read_holdout_inputs():
    df = pd.DataFrame({"split": ["holdout"], "x": [1]})
    assert len(S.open_split(df, "holdout", "replay")) == 1


def test_climatology_uses_training_years_only():
    # 2021 is soaked, earlier years are dry; a training-years climatology must not notice
    dry = rain_frame([0.0] * 60, start="2018-10-01")
    wet = rain_frame([50.0] * 60, start="2021-10-01")
    clim = F.dry_window_climatology(pd.concat([dry, wet]), train_years=[2018])
    assert clim.clim_dry_window.max() == 1.0        # driven by 2018 alone
