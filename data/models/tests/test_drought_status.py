"""Tests for availability-safe VCI3M monitoring statuses."""
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drought_status import calculate_drought_status, classify_vci3m


def synthetic_ndvi(current_value=0.26):
    rows = []
    for year in range(2010, 2016):
        for offset in range(0, 96, 16):
            feature_date = pd.Timestamp(year=year, month=1, day=1) + pd.Timedelta(days=offset)
            rows.append({
                "ward_id": 1,
                "ward_name": "Sample",
                "county": "Test",
                "feature_date": feature_date,
                "available_date": feature_date + pd.Timedelta(days=23),
                "ndvi": 0.2 + (year - 2010) * 0.12,
            })
    for offset in range(0, 96, 16):
        feature_date = pd.Timestamp(year=2025, month=1, day=1) + pd.Timedelta(days=offset)
        rows.append({
            "ward_id": 1,
            "ward_name": "Sample",
            "county": "Test",
            "feature_date": feature_date,
            "available_date": feature_date + pd.Timedelta(days=23),
            "ndvi": current_value,
        })
    return pd.DataFrame(rows)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(9.9, "extreme"), (10, "severe"), (20.9, "severe"),
     (21, "moderate"), (34.9, "moderate"), (35, "normal"),
     (49.9, "normal"), (50, "wet")],
)
def test_ndma_vci3m_condition_classes(value, expected):
    assert classify_vci3m(value) == expected


def test_calculates_observed_drought_watch_not_a_probability():
    # detrend=False: plain Kogan VCI against the raw historical range.
    result = calculate_drought_status(synthetic_ndvi(), "2025-06-01", detrend=False)
    row = result.iloc[0]

    assert row.drought_class == "severe"
    assert row.trigger_status == "drought_watch"
    assert row.indicator == "observed_vci3m"
    assert pd.isna(row.forecast_probability)
    assert row.available_date <= pd.Timestamp("2025-06-01")


def test_unavailable_recent_composite_is_not_used():
    result = calculate_drought_status(synthetic_ndvi(), "2025-03-01")

    assert result.iloc[0].feature_date == pd.Timestamp("2025-02-02")
    assert result.iloc[0].available_date <= pd.Timestamp("2025-03-01")
    assert result.iloc[0].trigger_status == "not_assessed"


def test_requires_full_six_composites_before_assessing():
    result = calculate_drought_status(synthetic_ndvi().iloc[:8], "2025-06-01")

    assert result.iloc[0].drought_class == "insufficient_data"
    assert result.iloc[0].trigger_status == "not_assessed"


def test_rejects_baseline_that_reaches_into_as_of_year():
    with pytest.raises(ValueError, match="baseline years must end before"):
        calculate_drought_status(synthetic_ndvi(), "2025-06-01", range(2010, 2026))


def test_detrending_levels_history_onto_the_reference_year():
    """A ward that greened strongly must be judged against its present level.

    The fixture climbs 0.12 NDVI a year. Without a trend correction the 2010 values sit
    in the historical range and lift the current reading's rank; after it, history is
    levelled to 2025 and the same reading is correctly seen as far below the ward's
    current normal.
    """
    raw = calculate_drought_status(synthetic_ndvi(), "2025-06-01", detrend=False).iloc[0]
    fixed = calculate_drought_status(synthetic_ndvi(), "2025-06-01", detrend=True).iloc[0]

    assert fixed.vci3m < raw.vci3m
    assert fixed.ndvi_trend_per_decade > 0.5      # the fixture's deliberate greening
    assert fixed.trigger_status == "drought_watch"


def test_mostly_built_up_wards_are_not_given_a_drought_class():
    """Too little farmland or grazing land to measure means no verdict, not a dry one."""
    veg = pd.Series({1: 0.10})                     # 10% vegetated: an urban ward
    result = calculate_drought_status(synthetic_ndvi(), "2025-06-01", veg_fraction=veg)
    row = result.iloc[0]

    assert row.drought_class == "not_assessed_insufficient_vegetation"
    assert row.trigger_status == "not_assessed"
    assert pd.isna(row.vci3m)
    assert pd.isna(row.forecast_probability)


def test_sufficiently_vegetated_wards_are_still_assessed():
    veg = pd.Series({1: 0.85})
    result = calculate_drought_status(synthetic_ndvi(), "2025-06-01", veg_fraction=veg)

    assert result.iloc[0].trigger_status == "drought_watch"
