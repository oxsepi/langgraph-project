from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from langgraph_project.database.models.domain_entity import DomainEntity
from langgraph_project.database.models.measurement import Measurement
from langgraph_project.database.models.metric_definition import MetricDefinition


def _to_decimal_or_none(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None
    return None


class MeasurementRepository:
    """Repository for persisting and querying time-series metric measurements."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_or_create_entity(
        self,
        *,
        workspace_id: uuid.UUID,
        entity_type: str,
        external_key: str,
        name: str | None = None,
    ) -> DomainEntity:
        clean_type = (entity_type or "endpoint")[:100]
        clean_key = (external_key or clean_type)[:255]
        clean_name = (name or clean_key)[:200]

        existing = self._session.scalars(
            select(DomainEntity).where(
                DomainEntity.workspace_id == workspace_id,
                DomainEntity.entity_type == clean_type,
                DomainEntity.external_key == clean_key,
            )
        ).first()
        if existing is not None:
            return existing

        entity = DomainEntity(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            entity_type=clean_type,
            external_key=clean_key,
            name=clean_name,
        )
        self._session.add(entity)
        self._session.flush()
        return entity

    def has_measurement_for_execution(
        self,
        *,
        api_execution_id: uuid.UUID,
        metric_definition_id: uuid.UUID,
    ) -> bool:
        existing_id = self._session.scalars(
            select(Measurement.id)
            .where(
                Measurement.api_execution_id == api_execution_id,
                Measurement.metric_definition_id == metric_definition_id,
            )
            .limit(1)
        ).first()
        return existing_id is not None

    def record_measurement(
        self,
        *,
        workspace_id: uuid.UUID,
        entity_type: str,
        entity_key: str,
        metric_definition_id: uuid.UUID,
        api_execution_id: uuid.UUID,
        value: Any,
        observed_at: datetime | None = None,
        raw_payload_id: uuid.UUID | None = None,
        quality: str = "good",
    ) -> Measurement | None:
        if value is None:
            return None

        if self.has_measurement_for_execution(
            api_execution_id=api_execution_id,
            metric_definition_id=metric_definition_id,
        ):
            return None

        entity = self.get_or_create_entity(
            workspace_id=workspace_id,
            entity_type=entity_type,
            external_key=entity_key,
            name=f"{entity_type}: {entity_key}" if entity_key != entity_type else entity_type,
        )

        value_numeric: Decimal | None = None
        value_text: str | None = None
        value_boolean: bool | None = None
        value_json: dict | list | None = None

        if isinstance(value, bool):
            value_boolean = value
        elif isinstance(value, (dict, list)):
            value_json = value
        else:
            dec = _to_decimal_or_none(value)
            if dec is not None:
                # Clamp scale to Numeric(24, 8)
                value_numeric = dec.quantize(Decimal("0.00000001")) if dec.as_tuple().exponent < -8 else dec
            else:
                value_text = str(value)

        row = Measurement(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            entity_id=entity.id,
            metric_definition_id=metric_definition_id,
            api_execution_id=api_execution_id,
            raw_payload_id=raw_payload_id,
            value_numeric=value_numeric,
            value_text=value_text,
            value_boolean=value_boolean,
            value_json=value_json,
            quality=quality if quality in ("good", "uncertain", "bad", "missing") else "good",
            observed_at=observed_at or datetime.now(timezone.utc),
        )
        self._session.add(row)
        self._session.flush()
        return row

    def list_available_metrics(
        self,
        workspace_id: uuid.UUID,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(
                MetricDefinition.key,
                MetricDefinition.name,
                MetricDefinition.unit,
                DomainEntity.entity_type,
                DomainEntity.external_key,
                func.count(Measurement.id).label("point_count"),
                func.max(Measurement.observed_at).label("latest_at"),
            )
            .join(MetricDefinition, Measurement.metric_definition_id == MetricDefinition.id)
            .join(DomainEntity, Measurement.entity_id == DomainEntity.id)
            .where(Measurement.workspace_id == workspace_id)
            .group_by(
                MetricDefinition.key,
                MetricDefinition.name,
                MetricDefinition.unit,
                DomainEntity.entity_type,
                DomainEntity.external_key,
            )
            .order_by(func.max(Measurement.observed_at).desc())
        )
        rows = self._session.execute(stmt).all()
        return [
            {
                "metric_key": r.key,
                "metric_name": r.name,
                "unit": r.unit,
                "entity_type": r.entity_type,
                "entity_key": r.external_key or r.entity_type,
                "point_count": int(r.point_count),
                "latest_at": r.latest_at.isoformat() if r.latest_at else "",
            }
            for r in rows
        ]

    def list_series(
        self,
        workspace_id: uuid.UUID,
        *,
        metric_key: str | None = None,
        entity_key: str | None = None,
        hours: int = 24,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clamped_hours = max(1, min(int(hours), 24 * 30))
        clamped_limit = max(1, min(int(limit), 2000))
        since = datetime.now(timezone.utc) - timedelta(hours=clamped_hours)

        stmt = (
            select(
                Measurement.id,
                Measurement.observed_at,
                Measurement.value_numeric,
                Measurement.value_text,
                Measurement.value_boolean,
                Measurement.value_json,
                Measurement.quality,
                MetricDefinition.key.label("metric_key"),
                MetricDefinition.name.label("metric_name"),
                MetricDefinition.unit.label("unit"),
                DomainEntity.entity_type.label("entity_type"),
                DomainEntity.external_key.label("entity_key"),
            )
            .join(MetricDefinition, Measurement.metric_definition_id == MetricDefinition.id)
            .join(DomainEntity, Measurement.entity_id == DomainEntity.id)
            .where(
                Measurement.workspace_id == workspace_id,
                Measurement.observed_at >= since,
            )
        )
        if metric_key:
            stmt = stmt.where(MetricDefinition.key == metric_key)
        if entity_key:
            stmt = stmt.where(DomainEntity.external_key == entity_key)

        stmt = stmt.order_by(Measurement.observed_at.asc()).limit(clamped_limit)
        rows = self._session.execute(stmt).all()

        results: list[dict[str, Any]] = []
        for r in rows:
            val: Any
            if r.value_numeric is not None:
                val = float(r.value_numeric)
            elif r.value_boolean is not None:
                val = r.value_boolean
            elif r.value_json is not None:
                val = r.value_json
            else:
                val = r.value_text

            results.append({
                "id": str(r.id),
                "observed_at": r.observed_at.isoformat() if r.observed_at else "",
                "value": val,
                "unit": r.unit,
                "metric_key": r.metric_key,
                "metric_name": r.metric_name,
                "entity_type": r.entity_type,
                "entity_key": r.entity_key or r.entity_type,
                "quality": r.quality,
            })
        return results
