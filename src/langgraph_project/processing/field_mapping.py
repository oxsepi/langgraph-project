from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Sequence
import uuid

from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.unit_converter import UnitConversionError, UnitConverter


class FieldMappingError(Exception):
    """Base error raised during payload field extraction or mapping."""


class MissingRequiredFieldError(FieldMappingError):
    """Raised when an active required field cannot be extracted from payload."""


@dataclass(frozen=True, slots=True)
class MappedMetricValue:
    """Represents a successfully extracted and mapped metric value."""
    metric_key: str
    metric_definition_id: uuid.UUID
    extracted_value: Any
    data_type: str
    unit: str | None
    source_path: str


@dataclass(frozen=True, slots=True)
class DiscoveredJSONPath:
    """A single leaf path discovered recursively from an arbitrary JSON payload."""
    path: str
    value_type: str
    sample_value: Any


_ARRAY_INDEX_REGEX = re.compile(r"^([a-zA-Z0-9_-]+)\[(\d+)\]$")


def extract_json_paths(
    payload: Any,
    *,
    max_paths: int = 100,
    max_depth: int = 6,
) -> list[DiscoveredJSONPath]:
    """Recursively discover dot/bracket JSON paths from any dict or list payload."""
    discovered: list[DiscoveredJSONPath] = []

    def _infer_type(val: Any) -> str:
        if isinstance(val, bool):
            return "boolean"
        if isinstance(val, int):
            return "integer"
        if isinstance(val, float):
            return "number"
        if isinstance(val, str):
            return "string"
        if val is None:
            return "null"
        return type(val).__name__

    def _walk(node: Any, prefix: str, depth: int) -> None:
        if len(discovered) >= max_paths or depth > max_depth:
            return
        if isinstance(node, dict):
            for key, val in node.items():
                if len(discovered) >= max_paths:
                    return
                key_str = str(key)
                next_path = f"{prefix}.{key_str}" if prefix else key_str
                if isinstance(val, (dict, list)):
                    _walk(val, next_path, depth + 1)
                else:
                    discovered.append(
                        DiscoveredJSONPath(
                            path=next_path,
                            value_type=_infer_type(val),
                            sample_value=val,
                        )
                    )
        elif isinstance(node, list):
            if not node:
                return
            # Inspect first item for array-of-objects/scalars so paths stay concise (e.g. results[0].temp)
            first = node[0]
            next_path = f"{prefix}[0]" if prefix else "[0]"
            if isinstance(first, (dict, list)):
                _walk(first, next_path, depth + 1)
            else:
                discovered.append(
                    DiscoveredJSONPath(
                        path=next_path,
                        value_type=_infer_type(first),
                        sample_value=first,
                    )
                )

    _walk(payload, "", 0)
    return discovered


def extract_value_by_path(payload: Any, path: str) -> Any:
    """Extract a value from nested dicts/lists using dot and bracket notation.
    
    Examples:
        - "pressure" -> payload["pressure"]
        - "data.telemetry.spp" -> payload["data"]["telemetry"]["spp"]
        - "wells[0].pressure" -> payload["wells"][0]["pressure"]
    """
    if payload is None:
        return None

    segments = path.strip().split(".")
    current: Any = payload

    for segment in segments:
        if current is None:
            return None

        # Check for array syntax like item[0]
        array_match = _ARRAY_INDEX_REGEX.match(segment)
        if array_match:
            key, index_str = array_match.groups()
            if not isinstance(current, dict) or key not in current:
                return None
            current = current[key]
            index = int(index_str)
            if not isinstance(current, (list, tuple)) or index >= len(current):
                return None
            current = current[index]
            continue

        # Standard dictionary access
        if isinstance(current, dict):
            if segment not in current:
                return None
            current = current[segment]
        elif isinstance(current, (list, tuple)) and segment.isdigit():
            idx = int(segment)
            if idx >= len(current):
                return None
            current = current[idx]
        else:
            return None

    return current


def apply_transformation(value: Any, config: dict[str, Any] | None) -> Any:
    """Apply optional transformations such as multiplier, offset, or default."""
    if not config:
        return value

    transformed = value

    # Fallback default if value was None
    if transformed is None and "default" in config:
        transformed = config["default"]

    if transformed is None:
        return None

    # Numerical transformations
    if isinstance(transformed, (int, float)):
        if "multiplier" in config:
            transformed = transformed * config["multiplier"]
        if "offset" in config:
            transformed = transformed + config["offset"]
        if "round" in config and isinstance(config["round"], int):
            transformed = round(transformed, config["round"])

    return transformed


class FieldMappingService:
    """Extracts, transforms, and maps raw API response fields to domain metric values."""

    @staticmethod
    def map_payload(
        payload: dict[str, Any] | list[Any],
        mappings: Sequence[tuple[APIFieldMapping, MetricDefinition]],
    ) -> list[MappedMetricValue]:
        """Map a raw payload against a sequence of (mapping, metric_definition) pairs."""
        results: list[MappedMetricValue] = []

        for mapping, metric in mappings:
            if not mapping.is_active or not metric.is_active:
                continue

            extracted = extract_value_by_path(payload, mapping.source_path)

            if extracted is None:
                if mapping.is_required:
                    raise MissingRequiredFieldError(
                        f"Required field '{mapping.source_path}' was not found in API response payload."
                    )
                # Check if a default exists in transform_config
                if mapping.transform_config and "default" in mapping.transform_config:
                    extracted = mapping.transform_config["default"]
                else:
                    continue

            # Apply value transformation if configured
            final_value = apply_transformation(extracted, mapping.transform_config)

            # Apply deterministic unit conversion when source_unit and target metric unit are configured
            source_unit = (
                mapping.transform_config.get("source_unit")
                if isinstance(mapping.transform_config, dict)
                else None
            )
            if (
                source_unit
                and metric.unit
                and isinstance(final_value, (int, float))
                and not isinstance(final_value, bool)
            ):
                round_digits = (
                    mapping.transform_config.get("round")
                    if isinstance(mapping.transform_config, dict)
                    and isinstance(mapping.transform_config.get("round"), int)
                    else None
                )
                try:
                    final_value = UnitConverter.convert(
                        final_value,
                        str(source_unit),
                        str(metric.unit),
                        round_digits=round_digits,
                    )
                except UnitConversionError as exc:
                    raise FieldMappingError(str(exc)) from exc

            results.append(
                MappedMetricValue(
                    metric_key=metric.key,
                    metric_definition_id=metric.id,
                    extracted_value=final_value,
                    data_type=metric.data_type,
                    unit=metric.unit,
                    source_path=mapping.source_path,
                )
            )

        return results
