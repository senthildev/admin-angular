"""Run independent, blocking I/O calls (database reads, counts) at the same time.

Endpoints are synchronous and each Firestore read is a network round trip (~10-50 ms), so a
handler that needs eight independent counts spends most of its time waiting. `gather` runs them
on a shared thread pool and returns the results in order. Firestore clients and SQLAlchemy
engines are thread-safe; context variables (request id for logs) are carried into the workers.
"""

from __future__ import annotations

import contextvars
import os
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("IO_POOL_WORKERS", "32")), thread_name_prefix="io")
_local = threading.local()


def _run_in_worker(ctx: contextvars.Context, fn: Callable[[], Any]) -> Any:
    _local.in_pool = True
    try:
        return ctx.run(fn)
    finally:
        _local.in_pool = False


def gather(*fns: Callable[[], Any]) -> list[Any]:
    """Calls every function concurrently and returns their results in order. The first
    exception is re-raised once all calls have finished. Nested calls run sequentially, so the
    pool can never deadlock waiting on itself."""
    if len(fns) <= 1 or getattr(_local, "in_pool", False):
        return [fn() for fn in fns]
    futures = [_pool.submit(_run_in_worker, contextvars.copy_context(), fn) for fn in fns]
    results, error = [], None
    for f in futures:
        try:
            results.append(f.result())
        except BaseException as exc:  # noqa: BLE001 - re-raised below after all calls settle
            error = error or exc
            results.append(None)
    if error is not None:
        raise error
    return results
