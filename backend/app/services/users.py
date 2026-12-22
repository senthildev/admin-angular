"""User records. Identity lives in Firebase Authentication; `users/{uid}` is the shared
profile document (also used by the mobile app). The console only writes its own fields
(see ADMIN_FIELDS) with merge semantics, never the app's game/sync fields."""

from __future__ import annotations

import re

ADMIN_FIELDS = {
    "displayName", "username", "email", "phone", "gender", "photoURL", "role", "status", "emailVerified",
    "phoneVerified", "lastLoginAt", "searchTokens", "address", "state", "postalCode", "country", "language",
    "timezone", "preferences", "source", "deactivatedAt", "registeredAt", "deletedAt",
}


def search_tokens(*texts: str) -> list[str]:
    """Lowercase word prefixes (2–20 chars) for `array_contains` search (Firestore has no full-text)."""
    out: set[str] = set()
    for t in texts:
        for word in re.split(r"[^a-z0-9+@._-]+", (t or "").lower()):
            for part in {word, *re.split(r"[@._-]", word)}:
                for n in range(2, min(len(part), 20) + 1):
                    out.add(part[:n])
    return sorted(out)[:400]


def only_admin_fields(data: dict) -> dict:
    return {k: v for k, v in data.items() if k in ADMIN_FIELDS}


def search_term(q: str) -> str:
    """The single term matched against `searchTokens`: the longest word, max 20 chars."""
    words = [w for w in re.split(r"[^a-z0-9+@._-]+", (q or "").lower()) if len(w) >= 2]
    return max(words, key=len)[:20] if words else ""
