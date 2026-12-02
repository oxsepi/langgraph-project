# Processing Architecture Decision Record

## Status

This record describes the processing package as it is implemented. `PROCESSING.md` is the behavioral reference. This document does not specify graph routing, workspace HTTP handlers, or measurement storage.

## Context

API payloads do not share one shape, and the numbers inside them do not share one unit. Safety checks need a yes-or-no comparison that does not depend on an LLM. The database already has `api_field_mappings`, `metric_definitions.unit`, and a JSON `metadata` column. It does not have a rules table or a unit table.

The graph guard needs the comparison. It does not, in the current code, need this package to load rows or write results.

## Decision

The package is three pure components:

1. `UnitConverter` holds a closed synonym list and fixed scale factors. Temperature is an affine conversion through Celsius. Every other supported dimension is linear through one base unit.
2. `FieldMappingService` reads paths that the caller already loaded as `APIFieldMapping` rows. `transform_config` may supply `default`, `multiplier`, `offset`, and `round`. The result is a `MappedMetricValue`, not a `measurements` insert.
3. `RuleEvaluator` compares one Python value with `RuleDefinition` values. Rules are parsed from `metadata_json["rules"]`. Every matching rule emits an alert. A null value emits none.

The components do not call each other. Unit conversion is not implied by `metric.unit` or by a multiplier.

## Rationale

- A fixed table keeps the conversion deterministic and free of network or database access. The cost is that `ton` means the factor written in code, which is a metric tonne, and unknown units fail closed.
- Path extraction returns `None` instead of raising so one optional field does not abort a payload. A required mapping is the point that turns `None` into `MissingRequiredFieldError`.
- Required misses ignore `default`. An optional miss may use `default`, and that default is then eligible for `multiplier` and `offset`. The two behaviors are separate so a required sensor path cannot be silently replaced.
- Scaling lives in `transform_config` rather than inside `UnitConverter` so a stored mapping can use a provider-specific factor. The unit converter remains available when the caller knows both unit strings.
- Rules stay in metric metadata so the existing JSON column can hold them without a new migration. The parser skips malformed items instead of failing the whole metric. It also does not prove that `severity` is one of the three named levels.
- All matching rules fire. A value can be both a warning and a critical alert. The evaluator does not choose a single highest severity.
- Null skips the rules. A missing observation is not treated as a violation by this package.
- Comparisons are plain Python operators. Strings can use `==`. Numbers use the ordered operators. Incomparable types become `RuleEvaluationError`.

## Data flow

```text
JSON payload + (APIFieldMapping, MetricDefinition) pairs
        |
        v
extract_value_by_path
        |
        v
apply_transformation
        |
        v
MappedMetricValue

UnitConverter.convert(value, from_unit, to_unit)
        independent of the mapping above

MappedMetricValue or a raw value
        |
        v
RuleEvaluator.evaluate
        |
        v
MetricEvaluationResult
```

The graph guard does not use the mapping half of this diagram. It looks up `metric_key` on the tool JSON object, or on `data`, and calls `RuleEvaluator.evaluate`. Workspace code writes the `rules` array that `parse_rules_from_metric` reads.

## Boundaries

This package does not:

- query or commit a session;
- insert measurements or audit events;
- run on a timer;
- apply `aggregation_method`;
- convert `metric.unit` automatically;
- reject a boolean passed to a numeric conversion or multiplier;
- validate severity strings.

## Security and correctness controls in scope

- Unknown units and cross-dimension conversions raise. They do not return the original number.
- Path indexes that are out of range return `None` rather than wrapping from the end.
- Header-style injection is not applicable here. The only string interpretation is a path segment or a unit synonym.
- Rule failures raise `RuleEvaluationError` instead of treating a broken comparison as "not triggered", except for a null value, which is defined as no violation.
- Inactive mappings and inactive metrics are omitted even when marked required.

These checks do not authorize a payload. The caller decides which mappings and rules are in scope for a workspace.

## Alternatives deferred

- A general unit library: deferred. The supported set is the synonym table in `unit_converter.py`.
- JSONPath or JSON Pointer: deferred. The implemented path language is dot segments plus one bracket index.
- Wiring `UnitConverter` into `map_payload`: not implemented. A multiplier remains a raw number.
- A `rules` table: deferred. Rules are JSON on the metric row.
- Stopping at the highest severity: not implemented. Every matching rule is returned.
- Using `default` to satisfy a required path: rejected by the current order. The required check raises first.
- Calling field mapping from the graph guard: not implemented. The guard matches metric keys, not `source_path`.

## Consequences

Callers that need a unit-normalized threshold must convert before `evaluate`. Callers that need a nested provider field must map before `evaluate`. The guard path does neither today.

`parse_rules_from_metric` is tolerant. A wrong `severity` or a missing `threshold` still becomes a `RuleDefinition`. The comparison then succeeds or raises depending on the value.

`round` and the unit factors use binary floats. Documented examples match the literals and Python `round`, not a decimal engineering standard.
