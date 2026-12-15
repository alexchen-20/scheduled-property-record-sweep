"""Typed property-record cleanup webhook and its retention decision."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from infrai import InfraiError, infrai


class MaintenanceRequest(BaseModel):
    record_id: str
    status: Literal["open", "closed"]
    closed_at: datetime | None = None
    object_key: str


class TenantDocument(BaseModel):
    record_id: str
    expires_at: datetime
    object_key: str


class InspectionReminder(BaseModel):
    record_id: str
    status: Literal["pending", "completed"]
    completed_at: datetime | None = None
    object_key: str


class PropertySweepRequest(BaseModel):
    as_of: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    maintenance_requests: list[MaintenanceRequest] = Field(default_factory=list)
    tenant_documents: list[TenantDocument] = Field(default_factory=list)
    inspection_reminders: list[InspectionReminder] = Field(default_factory=list)


class SweepDecision(BaseModel):
    stale_record_ids: list[str]
    deleted_object_keys: list[str]
    retained_count: int


def choose_stale_records(request: PropertySweepRequest) -> tuple[list[str], list[str]]:
    """Apply explicit retention windows and return record IDs paired with object keys."""
    as_of = request.as_of.astimezone(timezone.utc)
    stale: list[tuple[str, str]] = []

    for item in request.maintenance_requests:
        if item.status == "closed" and item.closed_at:
            if item.closed_at.astimezone(timezone.utc) <= as_of - timedelta(days=30):
                stale.append((item.record_id, item.object_key))

    for item in request.tenant_documents:
        if item.expires_at.astimezone(timezone.utc) <= as_of:
            stale.append((item.record_id, item.object_key))

    for item in request.inspection_reminders:
        if item.status == "completed" and item.completed_at:
            if item.completed_at.astimezone(timezone.utc) <= as_of - timedelta(days=7):
                stale.append((item.record_id, item.object_key))

    return [record_id for record_id, _ in stale], [key for _, key in stale]


def run_sweep(request: PropertySweepRequest) -> SweepDecision:
    record_ids, object_keys = choose_stale_records(request)
    total = (
        len(request.maintenance_requests)
        + len(request.tenant_documents)
        + len(request.inspection_reminders)
    )
    if object_keys:
        digest = hashlib.sha256("\n".join(sorted(object_keys)).encode()).hexdigest()
        infrai.storage.object.delete_batch(
            os.environ["PROPERTY_RECORDS_BUCKET"],
            keys=object_keys,
            idempotency_key=f"property-sweep-{digest}",
        )
    return SweepDecision(
        stale_record_ids=record_ids,
        deleted_object_keys=object_keys,
        retained_count=total - len(record_ids),
    )


app = FastAPI(title="Property record sweep")


@app.post("/sweeps/property-records", response_model=SweepDecision)
def sweep_property_records(request: PropertySweepRequest) -> SweepDecision:
    try:
        return run_sweep(request)
    except InfraiError as exc:
        client_status = exc.status_code if 400 <= exc.status_code < 500 else 502
        raise HTTPException(status_code=client_status, detail=exc.detail) from exc
