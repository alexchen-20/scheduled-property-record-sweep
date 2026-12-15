"""Prepare storage and register the daily property cleanup webhook."""

import os

from infrai import infrai


def register_cleanup() -> str:
    bucket = os.environ["PROPERTY_RECORDS_BUCKET"]
    task_url = os.environ["PROPERTY_SWEEP_URL"]
    infrai.storage.bucket.create(name=bucket)
    job = infrai.cron.create(
        cron_expr="15 2 * * *",
        task=task_url,
        payload={
            "maintenance_requests": [],
            "tenant_documents": [],
            "inspection_reminders": [],
        },
    )
    return str(job["job_id"])


if __name__ == "__main__":
    print(f"registered property cleanup job: {register_cleanup()}")
