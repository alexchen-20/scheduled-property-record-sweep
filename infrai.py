"""Small Infrai REST client for the capabilities used by this example."""

from __future__ import annotations

import os
import time
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import requests

BASE_URL = "https://api.infrai.cc"


class InfraiError(RuntimeError):
    """An error returned in an Infrai response envelope."""

    def __init__(self, code: str, detail: dict[str, Any], status_code: int) -> None:
        self.code = code
        self.detail = detail
        self.status_code = status_code
        super().__init__(f"{code}: {detail.get('message') or detail.get('hint') or 'request rejected'}")


class InfraiClient:
    def __init__(self) -> None:
        self.base_url = BASE_URL
        self.cron = SimpleNamespace(create=self._cron_create)
        self.storage = SimpleNamespace(
            bucket=SimpleNamespace(create=self._bucket_create),
            object=SimpleNamespace(delete_batch=self._object_delete_batch),
        )

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any],
        *,
        retry_429: bool,
    ) -> dict[str, Any]:
        for attempt in range(4):
            response = requests.request(
                method=method,
                url=f"{self.base_url}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {os.environ['INFRAI_API_KEY']}"},
                timeout=30,
            )
            try:
                envelope = response.json()
            except requests.exceptions.JSONDecodeError:
                response.raise_for_status()
                raise RuntimeError("Infrai returned a response without a JSON envelope")

            if response.status_code == 429 and retry_429 and attempt < 3:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else float(2**attempt)
                time.sleep(delay)
                continue

            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(
                    str(error.get("code", "INFRAI_REQUEST_REJECTED")),
                    error,
                    response.status_code,
                )
            if response.status_code >= 500:
                response.raise_for_status()
            return envelope.get("data") or {}

        raise RuntimeError("retry budget exhausted")

    def _cron_create(self, *, cron_expr: str, task: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/cron/create",
            {"cron_expr": cron_expr, "task": task, "payload": payload},
            retry_429=True,
        )

    def _bucket_create(self, *, name: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/storage/bucket/create",
            {"name": name},
            retry_429=True,
        )

    def _object_delete_batch(
        self, bucket: str, *, keys: list[str], idempotency_key: str
    ) -> dict[str, Any]:
        encoded_bucket = quote(bucket, safe="")
        return self._request(
            "POST",
            f"/v1/storage/object/delete_batch/{encoded_bucket}",
            {"keys": keys, "idempotency_key": idempotency_key},
            retry_429=True,
        )


infrai = InfraiClient()
