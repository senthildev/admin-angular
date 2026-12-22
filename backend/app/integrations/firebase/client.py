"""Firebase Admin SDK, initialised once with Application Default Credentials (Cloud Run /
Functions service account in production; emulators locally via *_EMULATOR_HOST)."""

import os
from functools import lru_cache

import firebase_admin
from firebase_admin import auth, firestore, storage

from app.core.config import get_settings


@lru_cache
def firebase_app() -> firebase_admin.App:
    settings = get_settings()
    options = {"projectId": settings.firebase_project_id, "storageBucket": settings.bucket}
    if os.environ.get("FIRESTORE_EMULATOR_HOST") or os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"):
        # Emulators need no real credentials.
        from google.auth.credentials import AnonymousCredentials

        class _Anon(firebase_admin.credentials.Base):
            def get_credential(self):
                return AnonymousCredentials()

        return firebase_admin.initialize_app(_Anon(), options)
    return firebase_admin.initialize_app(options=options)


def firestore_client():
    return firestore.client(firebase_app())


def auth_client():
    firebase_app()
    return auth


def bucket():
    return storage.bucket(app=firebase_app())
