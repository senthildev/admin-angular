"""Rate limits.

- `memory_limiter`: per-instance sliding window for general API traffic (cheap).
- `db_limit`: shared across instances, stored in `rateLimits/{sha256}` with an `expiresAt`
  (configure a Firestore TTL policy on it). Used for sign-in, password reset and OTPs.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from app.core.exceptions import RateLimited
from app.repositories.base import Database, now


class MemoryLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_s: float = 60.0) -> bool:
        t = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and t - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            return True


memory_limiter = MemoryLimiter()


def hashed(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def db_limit(db: Database, key: str, *, limit: int, window: timedelta, message: str = "Too many attempts. Try again later.") -> None:
    repo = db.repo("rateLimits")
    doc_id = hashed(f"admin:{key}")
    doc = repo.get(doc_id)
    ts = now()
    if not doc or (doc.get("expiresAt") and doc["expiresAt"] < ts):
        repo.upsert(doc_id, {"count": 1, "expiresAt": ts + window})
        return
    if int(doc.get("count", 0)) >= limit:
        raise RateLimited(message)
    repo.increment(doc_id, "count", 1)
