"""F-04 仅用合成采样点，刻意选取不等距且斜率不同的线段。"""

from math import inf, nan, nextafter

import pytest
from pydantic import ValidationError

from optoeda.core.photodiode import (
    ResponsivityCurve,
    quantum_efficiency,
    responsivity_from_qe,
)
from optoeda.core.units import wavelength_to_m

POINTS = ((1300e-9, 0.9), (1500e-9, 0.8), (1600e-9, 1.0))
EVIDENCE = {"source": "本测试合成数据", "conditions": "假定温度与偏压恒定"}


@pytest.fixture
def curve():
    return ResponsivityCurve(points=POINTS, **EVIDENCE)


def test_exact_samples_and_provenance(curve):
    for wavelength, response in POINTS:
        assert curve.at(wavelength) == response
    assert curve.at(wavelength_to_m(1600, "nm")) == 1.0
    assert curve.model_dump() == dict(points=POINTS, **EVIDENCE)
    with pytest.raises(ValidationError, match="frozen"):
        curve.source = "其他来源"


@pytest.mark.parametrize("nm, expected", [(1350, 0.875), (1550, 0.9), (1575, 0.95)])
def test_local_interpolation(curve, nm, expected):
    assert curve.at(wavelength_to_m(nm, "nm")) == pytest.approx(expected, rel=1e-12, abs=0)


def test_zero_response():
    curve = ResponsivityCurve(points=((500e-9, 0), (600e-9, 0)), **EVIDENCE)
    assert curve.at(550e-9) == 0


def test_same_endpoints_in_different_units():
    curve = ResponsivityCurve(points=((1450e-9, 0.6), (1600e-9, 0.7)), **EVIDENCE)
    assert curve.at(wavelength_to_m(1.45, "µm")) == 0.6
    assert curve.at(wavelength_to_m(1.6, "µm")) == 0.7


def test_interpolated_response_at_unity_qe_is_still_valid():
    points = tuple((x, responsivity_from_qe(1, x)) for x in (1500e-9, 1600e-9))
    curve = ResponsivityCurve(points=points, **EVIDENCE)
    for nm in range(1501, 1600):
        x = wavelength_to_m(nm, "nm")
        assert quantum_efficiency(curve.at(x), x) == pytest.approx(1, rel=1e-12, abs=0)


@pytest.mark.parametrize("wavelength", [nextafter(1300e-9, 0), nextafter(1600e-9, inf)])
def test_no_extrapolation_even_one_float_beyond_endpoint(curve, wavelength):
    with pytest.raises(ValueError, match="wavelength_m.*禁止外推"):
        curve.at(wavelength)


@pytest.mark.parametrize("wavelength", [0, -1, inf, nan, True, "1.55e-6"])
def test_invalid_query(curve, wavelength):
    with pytest.raises(ValidationError):
        curve.at(wavelength)


@pytest.mark.parametrize(
    "points",
    [
        (), (POINTS[0],), (POINTS[0], POINTS[0]), POINTS[::-1],
        ((0, 0), POINTS[0]), ((850e-9, 0.9), POINTS[0]),  # 外量子效率超界
        ((800e-9, -0.1), POINTS[0]), ((nan, 0), POINTS[0]),
        ((800e-9, inf), POINTS[0]), ((800e-9, True), POINTS[0]),
    ],
)
def test_invalid_samples(points):
    with pytest.raises(ValidationError):
        ResponsivityCurve(points=points, **EVIDENCE)


@pytest.mark.parametrize("field", ["source", "conditions"])
def test_evidence_required(field):
    missing = EVIDENCE.copy()
    del missing[field]
    with pytest.raises(ValidationError, match=field):
        ResponsivityCurve(points=POINTS, **missing)
    with pytest.raises(ValidationError, match=field):
        ResponsivityCurve(points=POINTS, **missing, **{field: "  "})
