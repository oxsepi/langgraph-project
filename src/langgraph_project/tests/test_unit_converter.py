from __future__ import annotations

import pytest

from langgraph_project.processing.unit_converter import (
    IncompatibleUnitError,
    UnitConverter,
    UnknownUnitError,
)


def test_pressure_conversions():
    # 100 bar to psi (100 * 14.5037738 = 1450.38)
    assert UnitConverter.convert(100, "bar", "psi", round_digits=2) == 1450.38

    # psi to bar
    assert UnitConverter.convert(1450.38, "psi", "bar", round_digits=1) == 100.0

    # mpa to psi (1 MPa = 10 bar = 145.04 psi)
    assert UnitConverter.convert(1, "mpa", "psi", round_digits=2) == 145.04

    # kpa to psi
    assert UnitConverter.convert(1000, "kpa", "psi", round_digits=2) == 145.04


def test_temperature_conversions():
    # 100 Celsius to Fahrenheit: 100 * 9/5 + 32 = 212
    assert UnitConverter.convert(100, "celsius", "fahrenheit", round_digits=1) == 212.0

    # 32 Fahrenheit to Celsius: 0
    assert UnitConverter.convert(32, "fahrenheit", "celsius", round_digits=1) == 0.0

    # 25 Celsius to Kelvin: 298.15
    assert UnitConverter.convert(25, "°C", "K", round_digits=2) == 298.15

    # 300 Kelvin to Celsius: 26.85
    assert UnitConverter.convert(300, "kelvin", "celsius", round_digits=2) == 26.85


def test_flow_rate_conversions():
    # 100 gpm to lpm (100 / 0.26417205 ≈ 378.54)
    assert UnitConverter.convert(100, "gpm", "lpm", round_digits=2) == 378.54

    # m3/hr to gpm
    assert UnitConverter.convert(10, "m3/hr", "gpm", round_digits=1) == 44.0


def test_length_and_weight_conversions():
    # 100 meters to feet (100 / 0.3048 ≈ 328.08)
    assert UnitConverter.convert(100, "m", "ft", round_digits=2) == 328.08

    # 50 klbs to lbs
    assert UnitConverter.convert(50, "klbs", "lbs", round_digits=0) == 50000.0


def test_same_unit_conversion():
    assert UnitConverter.convert(42.5, "psi", "psi") == 42.5
    assert UnitConverter.convert(100.0, "BAR", "bar") == 100.0


def test_incompatible_dimensions_raise():
    # Cannot convert pressure to temperature
    with pytest.raises(IncompatibleUnitError):
        UnitConverter.convert(100, "psi", "celsius")

    # Cannot convert length to weight
    with pytest.raises(IncompatibleUnitError):
        UnitConverter.convert(10, "m", "kg")


def test_unknown_unit_raises():
    with pytest.raises(UnknownUnitError):
        UnitConverter.convert(100, "psi", "quantum_flukes")
