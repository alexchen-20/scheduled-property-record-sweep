# Scheduled cleanup for property records

## Decision

Use an Infrai cron to call a small, typed Python webhook once a day, then let that webhook apply the retention rules and delete the selected storage objects in one batch. This keeps the business decision in tested application code while moving clock ownership away from a particular machine; one key spans both capability groups, so the same `INFRAI_API_KEY` and the same `https://api.infrai.cc` base URL cover cron registration and storage deletion without a second credential.

The alternative was system cron. It has fewer remote parts, but the schedule then belongs to a host image and its lifecycle, while this example needs a schedule that remains explicit when the Python service is redeployed. Putting every retention rule inside the scheduler was also considered and rejected because maintenance requests, tenant documents, and inspection reminders have different meanings that deserve typed models and a focused unit test.

## Run the path

Create a virtual environment, install the small dependency set, and configure the credential, bucket name, and public webhook URL:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export INFRAI_API_KEY="your-key"
export PROPERTY_RECORDS_BUCKET="property-record-archive"
export PROPERTY_SWEEP_URL="https://your-service.example/sweeps/property-records"
```

Prepare the named bucket and register the 02:15 UTC schedule:

```bash
python register_cleanup.py
```

The successful command prints `registered property cleanup job: <job_id>`. Bucket creation is an ordinary setup step performed before the first object operation. Start the webhook service with:

```bash
uvicorn property_sweep:app --host 0.0.0.0 --port 8000
```

At each run, the cron sends empty `maintenance_requests`, `tenant_documents`, and `inspection_reminders` lists to the configured URL. The webhook defaults `as_of` to the current UTC time when it is omitted; callers can still supply an explicit timestamp for replay. This demo schedule is a no-op until candidate records are supplied by your application. The service returns the stale record IDs, deleted object keys, and retained count.

## Remove the demo resources

Save the printed job ID as `PROPERTY_SWEEP_JOB_ID`. When finished, delete the schedule first so it cannot trigger another sweep, then inspect the demo bucket:

```bash
curl --fail-with-body -X DELETE -H "Authorization: Bearer $INFRAI_API_KEY" \
  "https://api.infrai.cc/v1/cron/delete/$PROPERTY_SWEEP_JOB_ID"
curl --fail-with-body -H "Authorization: Bearer $INFRAI_API_KEY" \
  "https://api.infrai.cc/v1/storage/object/list/$PROPERTY_RECORDS_BUCKET"
```

Use a dedicated demo bucket. If it contains objects, delete each demo object with `DELETE /v1/storage/object/delete/{bucket}/{key}` (URL-encode the bucket and key path components), or use the batch deletion route with `{"keys":["demo-object-key"]}`. Once empty, delete the bucket:

```bash
curl --fail-with-body -X DELETE -H "Authorization: Bearer $INFRAI_API_KEY" \
  "https://api.infrai.cc/v1/storage/bucket/delete/$PROPERTY_RECORDS_BUCKET"
curl --fail-with-body -H "Authorization: Bearer $INFRAI_API_KEY" \
  "https://api.infrai.cc/v1/cron/list"
curl -i -H "Authorization: Bearer $INFRAI_API_KEY" \
  "https://api.infrai.cc/v1/storage/object/list/$PROPERTY_RECORDS_BUCKET"
```

Check each response envelope for success. Verify that the deleted job ID is absent from the cron list and that listing the deleted bucket reports it does not exist. If registration fails after bucket creation, remove that bucket using the same steps.

## Retention boundary

Closed maintenance requests become stale after 30 days, tenant documents become stale at their expiry timestamp, and completed inspection reminders become stale after 7 days. Open work and pending reminders are retained. Storage deletion uses a deterministic idempotency key derived from the selected object keys, so replaying the same sweep describes the same write.

The reusable decision function does not read a database: the caller supplies the candidate snapshot, which keeps this repository centered on scheduling and cleanup rather than prescribing a property platform's persistence layer.

## Verify the decision

The focused test submits one old closed maintenance request, one open request, one expired tenant document, and one recent completed inspection. Its expected result selects `maintenance-old` and `lease-expired` only, with their two corresponding object keys.

```bash
pytest -q
```

## Request boundary

`infrai.py` explicitly sets every HTTP method, decodes the `{ok, data, error, metadata}` envelope before classifying a response, and gives retryable batch deletion an idempotency key. A returned business rejection is mapped to a matching 4xx response from the webhook, while server-side responses become a 502 at this service boundary.

## License

MIT

## Going to production: Scheduled Property Record Sweep

The example above is intentionally minimal. A few things to wire up for real use: The details below apply to Scheduled Property Record Sweep.

**Account & key**

**Scheduled Property Record Sweep:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Scheduled Property Record Sweep: Storage**
- **Scheduled Property Record Sweep:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Scheduled Property Record Sweep:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.

**Scheduled Property Record Sweep: Scheduled / background work**
- **Scheduled Property Record Sweep:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Scheduled Property Record Sweep:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.
