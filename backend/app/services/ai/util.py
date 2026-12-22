from datetime import UTC, datetime


def aware(value: object) -> datetime | None:
    """Timestamps as timezone-aware UTC (SQLite returns naive values; Firestore aware ones)."""
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)
