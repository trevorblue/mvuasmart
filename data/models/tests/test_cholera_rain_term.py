"""C1's rainfall term must not be one-directional.

Written 22 Dec 2026 after the previous version was found to be measurably wrong: it rose
monotonically with rainfall, so a total drought scored as the LOWEST possible cholera risk.
Kenya's 2022 outbreak was drought-driven, so that is not a rounding error - it is the
failure case.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cholera_risk import DROUGHT_RATIO, rain_term  # noqa: E402

NOV = pd.Timestamp("2026-11-15")   # short rains
MAY = pd.Timestamp("2026-05-15")   # long rains
AUG = pd.Timestamp("2026-08-15")   # neither


def term(ratios, when):
    return rain_term(pd.Series(ratios), when).tolist()


def test_drought_raises_risk_rather_than_lowering_it():
    """The 2022 failure case: no rain at all must not read as no risk."""
    dry, normal = term([0.0, 1.0], NOV)
    assert dry > normal, "a total drought must score above a normal season"
    assert dry == pytest.approx(1.0), "no rain at all is the top of the dry arm"


def test_heavy_rain_raises_risk_in_the_short_rains():
    normal, heavy = term([1.0, 2.0], NOV)
    assert heavy > normal


def test_heavy_rain_does_not_raise_risk_in_the_long_rains():
    """April-June rain is associated with LOWER cholera risk, so the wet arm is off."""
    normal, heavy = term([1.0, 2.0], MAY)
    assert heavy == pytest.approx(normal) == pytest.approx(0.0)


def test_the_curve_is_u_shaped_not_monotonic():
    """A monotonic term is the documented warning-matrix pathology. Check both arms."""
    values = term([0.0, 0.3, 1.0, 1.6, 2.5], NOV)
    assert values[0] > values[1] > values[2], "the dry arm must fall towards normal"
    assert values[2] < values[3] < values[4], "the wet arm must rise away from normal"


def test_the_quiet_zone_sits_around_normal():
    assert term([1.0], NOV)[0] == pytest.approx(0.0)
    assert term([DROUGHT_RATIO], NOV)[0] == pytest.approx(0.0)


def test_missing_rainfall_is_treated_as_normal_not_as_drought():
    """An absent measurement must not fabricate a drought signal."""
    assert rain_term(pd.Series([float("nan")]), NOV).tolist() == pytest.approx([0.0])


def test_output_stays_in_range():
    for when in (NOV, MAY, AUG):
        for v in term([-1.0, 0.0, 1.0, 5.0, 50.0], when):
            assert 0.0 <= v <= 1.0
