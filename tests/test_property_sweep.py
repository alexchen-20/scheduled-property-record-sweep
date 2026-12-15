from datetime import datetime, timezone

from property_sweep import PropertySweepRequest, choose_stale_records


def test_sweep_selects_only_records_past_their_retention_window() -> None:
    request = PropertySweepRequest.model_validate(
        {
            "as_of": "2026-09-30T12:00:00Z",
            "maintenance_requests": [
                {
                    "record_id": "maintenance-old",
                    "status": "closed",
                    "closed_at": "2026-08-01T09:00:00Z",
                    "object_key": "maintenance/old-photo.jpg",
                },
                {
                    "record_id": "maintenance-open",
                    "status": "open",
                    "object_key": "maintenance/active-photo.jpg",
                },
            ],
            "tenant_documents": [
                {
                    "record_id": "lease-expired",
                    "expires_at": "2026-09-29T00:00:00Z",
                    "object_key": "tenants/expired-lease.pdf",
                }
            ],
            "inspection_reminders": [
                {
                    "record_id": "inspection-recent",
                    "status": "completed",
                    "completed_at": "2026-09-28T10:00:00Z",
                    "object_key": "inspections/recent.json",
                }
            ],
        }
    )

    record_ids, object_keys = choose_stale_records(request)

    assert request.as_of == datetime(2026, 9, 30, 12, tzinfo=timezone.utc)
    assert record_ids == ["maintenance-old", "lease-expired"]
    assert object_keys == ["maintenance/old-photo.jpg", "tenants/expired-lease.pdf"]


def test_scheduled_payload_defaults_to_current_time() -> None:
    before = datetime.now(timezone.utc)
    request = PropertySweepRequest.model_validate({
        "maintenance_requests": [],
        "tenant_documents": [],
        "inspection_reminders": [],
    })
    after = datetime.now(timezone.utc)

    assert before <= request.as_of <= after
    assert choose_stale_records(request) == ([], [])


def test_registered_payload_is_accepted_by_webhook(monkeypatch) -> None:
    import infrai as client_module
    import register_cleanup
    from property_sweep import sweep_property_records

    calls = []

    def request(method, path, payload, *, retry_429):
        calls.append((method, path, payload))
        return {"job_id": "test-job"} if path == "/v1/cron/create" else {}

    monkeypatch.setenv("PROPERTY_RECORDS_BUCKET", "test-bucket")
    monkeypatch.setenv("PROPERTY_SWEEP_URL", "https://property-sweep.invalid/sweeps/property-records")
    monkeypatch.setattr(client_module.infrai, "_request", request)

    assert register_cleanup.register_cleanup() == "test-job"
    method, path, body = calls[-1]
    assert (method, path) == ("POST", "/v1/cron/create")
    assert body["task"] == "https://property-sweep.invalid/sweeps/property-records"
    assert body["cron_expr"] == "15 2 * * *"
    result = sweep_property_records(PropertySweepRequest.model_validate(body["payload"]))
    assert result.stale_record_ids == []
    assert result.deleted_object_keys == []
    assert result.retained_count == 0
    assert len(calls) == 2
