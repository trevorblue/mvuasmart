"""Tests for dated ENSO and Kenya seasonal-context display safeguards."""
from datetime import date
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from seasonal_context import load_seasonal_context


def test_context_keeps_enso_strength_separate_from_kenya_rainfall():
    context = load_seasonal_context("2026-10-15")
    noaa = next(source for source in context["sources"] if source["organization"] == "NOAA CPC")
    icpac = next(source for source in context["sources"] if source["organization"] == "ICPAC")

    assert noaa["geographic_scale"] == "Pacific ENSO index, not Kenya"
    assert noaa["probabilities"][1]["probability_percent"] == 81
    assert icpac["rainfall_statements"][0]["area"] == "North-eastern Kenya"
    assert context["icpac_status"] == "in_season"
    assert "not a flood or drought probability" in icpac["notes"][1]


def test_context_marks_old_season_outside_its_valid_period():
    context = load_seasonal_context(date(2027, 1, 1))
    assert context["icpac_status"] == "outside_valid_period"
