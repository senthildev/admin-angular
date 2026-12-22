"""Shared FastAPI dependencies for the database and identity provider (overridable in tests)."""

from app.integrations.firebase.identity import Identity, get_identity
from app.repositories.base import Database
from app.repositories.factory import get_database


def db_dep() -> Database:
    return get_database()


def identity_dep() -> Identity:
    return get_identity()
