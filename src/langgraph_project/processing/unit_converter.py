from __future__ import annotations

from typing import Callable, ClassVar


class UnitConversionError(Exception):
    """Base exception for unit conversion failures."""


class UnknownUnitError(UnitConversionError):
    """Raised when a unit string is not recognized."""


class IncompatibleUnitError(UnitConversionError):
    """Raised when attempting to convert between different physical dimensions."""


class UnitConverter:
    """Deterministic converter for industrial and engineering measurement units."""

    _SYNONYMS: ClassVar[dict[str, str]] = {
        # Pressure
        "psi": "psi",
        "bar": "bar",
        "bars": "bar",
        "kpa": "kpa",
        "mpa": "mpa",
        "atm": "atm",
        # Temperature
        "c": "celsius",
        "celsius": "celsius",
        "degc": "celsius",
        "°c": "celsius",
        "f": "fahrenheit",
        "fahrenheit": "fahrenheit",
        "degf": "fahrenheit",
        "°f": "fahrenheit",
        "k": "kelvin",
        "kelvin": "kelvin",
        # Flow rate
        "gpm": "gpm",
        "lpm": "lpm",
        "m3/h": "m3_per_hr",
        "m3/hr": "m3_per_hr",
        "m3_per_hr": "m3_per_hr",
        # Length
        "m": "m",
        "meter": "m",
        "meters": "m",
        "ft": "ft",
        "foot": "ft",
        "feet": "ft",
        "in": "in",
        "inch": "in",
        "inches": "in",
        "km": "km",
        # Weight / Force
        "klbs": "klbs",
        "klb": "klbs",
        "lbs": "lbs",
        "lb": "lbs",
        "pound": "lbs",
        "pounds": "lbs",
        "kg": "kg",
        "ton": "ton",
        "tonne": "ton",
    }

    # Factor to base unit (psi for pressure, gpm for flow, m for length, klbs for force)
    _LINEAR_SCALES: ClassVar[dict[str, tuple[str, float]]] = {
        # Dimension: "pressure", Base: "psi"
        "psi": ("pressure", 1.0),
        "bar": ("pressure", 14.5037738),
        "kpa": ("pressure", 0.145037738),
        "mpa": ("pressure", 145.037738),
        "atm": ("pressure", 14.6959488),
        # Dimension: "flow_rate", Base: "gpm"
        "gpm": ("flow_rate", 1.0),
        "lpm": ("flow_rate", 0.26417205),
        "m3_per_hr": ("flow_rate", 4.40286754),
        # Dimension: "length", Base: "m"
        "m": ("length", 1.0),
        "ft": ("length", 0.3048),
        "in": ("length", 0.0254),
        "km": ("length", 1000.0),
        # Dimension: "weight", Base: "klbs"
        "klbs": ("weight", 1.0),
        "lbs": ("weight", 0.001),
        "kg": ("weight", 0.00220462),
        "ton": ("weight", 2.20462),
    }

    @classmethod
    def canonicalize(cls, unit_str: str) -> str:
        """Normalize unit text (e.g., '°C' -> 'celsius', 'BAR' -> 'bar')."""
        cleaned = unit_str.strip().lower()
        if cleaned in cls._SYNONYMS:
            return cls._SYNONYMS[cleaned]
        raise UnknownUnitError(f"Unrecognized unit '{unit_str}'.")

    @classmethod
    def convert(
        cls,
        value: float | int,
        from_unit: str,
        to_unit: str,
        round_digits: int | None = None,
    ) -> float:
        """Convert a numerical value between compatible units."""
        u_from = cls.canonicalize(from_unit)
        u_to = cls.canonicalize(to_unit)

        if u_from == u_to:
            val = float(value)
            return round(val, round_digits) if round_digits is not None else val

        # Handle temperature specifically due to non-zero origin offsets
        temp_units = {"celsius", "fahrenheit", "kelvin"}
        if u_from in temp_units or u_to in temp_units:
            if not (u_from in temp_units and u_to in temp_units):
                raise IncompatibleUnitError(
                    f"Cannot convert between temperature unit '{from_unit}' and non-temperature unit '{to_unit}'."
                )
            result = cls._convert_temperature(float(value), u_from, u_to)
            return round(result, round_digits) if round_digits is not None else result

        # Linear conversions
        if u_from not in cls._LINEAR_SCALES or u_to not in cls._LINEAR_SCALES:
            raise UnknownUnitError(f"Conversion logic not defined for '{from_unit}' or '{to_unit}'.")

        dim_from, factor_from = cls._LINEAR_SCALES[u_from]
        dim_to, factor_to = cls._LINEAR_SCALES[u_to]

        if dim_from != dim_to:
            raise IncompatibleUnitError(
                f"Cannot convert between different physical dimensions: '{dim_from}' ({from_unit}) and '{dim_to}' ({to_unit})."
            )

        # Convert to base unit, then to target unit
        base_value = float(value) * factor_from
        target_value = base_value / factor_to

        return round(target_value, round_digits) if round_digits is not None else target_value

    @staticmethod
    def _convert_temperature(val: float, u_from: str, u_to: str) -> float:
        # Step 1: to Celsius
        if u_from == "celsius":
            celsius = val
        elif u_from == "fahrenheit":
            celsius = (val - 32.0) * (5.0 / 9.0)
        elif u_from == "kelvin":
            celsius = val - 273.15
        else:
            raise UnknownUnitError(u_from)

        # Step 2: Celsius to target
        if u_to == "celsius":
            return celsius
        elif u_to == "fahrenheit":
            return celsius * (9.0 / 5.0) + 32.0
        elif u_to == "kelvin":
            return celsius + 273.15
        else:
            raise UnknownUnitError(u_to)
