"""Builds the configured database. Fails startup clearly if the provider cannot initialise;
never silently switches providers."""

from functools import lru_cache

from app.core.config import get_settings
from app.repositories.base import Database


class DatabaseConfigError(RuntimeError):
    pass


@lru_cache
def get_database() -> Database:
    settings = get_settings()
    if settings.database_provider == "firestore":
        from app.integrations.firebase.client import firestore_client
        from app.repositories.firestore.repository import FirestoreDatabase

        return FirestoreDatabase(firestore_client())
    if settings.database_provider == "postgresql":
        if not settings.database_url:
            raise DatabaseConfigError("DATABASE_PROVIDER=postgresql but DATABASE_URL is not set.")
        from app.repositories.postgresql.repository import PostgresDatabase

        return PostgresDatabase(settings.database_url)
    raise DatabaseConfigError(f"Unknown DATABASE_PROVIDER {settings.database_provider!r}")
