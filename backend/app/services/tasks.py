"""Background work (bulk messaging, scheduled publishing, backups, AI reports).

`enqueue(name, payload)` runs a registered handler outside the HTTP request:
- TASK_MODE=inline (development/tests): in a background thread of this process (tests can
  call `run_now` to execute synchronously).
- TASK_MODE=cloud_tasks (production): creates a Cloud Tasks HTTP task that POSTs to
  `{TASKS_TARGET_URL}/tasks/{name}` with an OIDC token for TASKS_SERVICE_ACCOUNT; the
  /tasks endpoint verifies that token before running the handler.
Handlers must be idempotent: Cloud Tasks retries on failure.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("admin.tasks")

Handler = Callable[[dict], Any]
_handlers: dict[str, Handler] = {}
#: Tests set this to run tasks synchronously.
SYNC = os.environ.get("TASK_MODE") == "sync"


def task(name: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _handlers[name] = fn
        return fn

    return register


def run_now(name: str, payload: dict) -> Any:
    handler = _handlers.get(name)
    if handler is None:
        raise KeyError(f"No task handler named {name!r}")
    return handler(payload)


def enqueue(name: str, payload: dict, *, delay_seconds: int = 0) -> str:
    if name not in _handlers:
        raise KeyError(f"No task handler named {name!r}")
    mode = "sync" if SYNC else os.environ.get("TASK_MODE", "inline")
    if mode == "sync":
        run_now(name, payload)
        return "sync"
    if mode == "cloud_tasks":
        return _cloud_task(name, payload, delay_seconds)

    def runner():
        try:
            run_now(name, payload)
        except Exception:
            logger.exception("background task failed", extra={"action": name})

    timer = threading.Timer(delay_seconds, runner)
    timer.daemon = True
    timer.start()
    return "inline"


def _cloud_task(name: str, payload: dict, delay_seconds: int) -> str:
    from datetime import UTC, datetime, timedelta

    from google.cloud import tasks_v2  # optional: pip install google-cloud-tasks
    from google.protobuf import timestamp_pb2

    client = tasks_v2.CloudTasksClient()
    parent = os.environ["TASKS_QUEUE"]  # projects/<p>/locations/<r>/queues/<q>
    t: dict[str, Any] = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": f"{os.environ['TASKS_TARGET_URL'].rstrip('/')}/tasks/{name}",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload, default=str).encode(),
            "oidc_token": {"service_account_email": os.environ["TASKS_SERVICE_ACCOUNT"]},
        }
    }
    if delay_seconds:
        ts = timestamp_pb2.Timestamp()
        ts.FromDatetime(datetime.now(UTC) + timedelta(seconds=delay_seconds))
        t["schedule_time"] = ts
    return client.create_task(request={"parent": parent, "task": t}).name


def registered() -> list[str]:
    return sorted(_handlers)
