"""Server-side configuration. Non-secret values come from the environment; secrets are
resolved through the secret store (see app/services/secrets.py), never from the browser."""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"

    # Firebase / Google Cloud
    # Cloud Functions/Run set GCLOUD_PROJECT / GOOGLE_CLOUD_PROJECT (FIREBASE_* names are reserved there).
    firebase_project_id: str = Field(default="demo-admin", validation_alias=AliasChoices(
        "FIREBASE_PROJECT_ID", "ADMIN_PROJECT_ID", "GCLOUD_PROJECT", "GOOGLE_CLOUD_PROJECT"))
    storage_bucket: str = ""  # defaults to <project>.firebasestorage.app

    # Firebase Hosting rewrites <your-site>/admin/api/** to this service.
    api_prefix: str = "/admin/api/v1"
    # Browser origins allowed to call the API cross-origin (the console normally calls it on its own origin).
    allowed_origins: list[str] = ["http://localhost:4300", "http://127.0.0.1:4300"]
    # When set, /admin/api/** answers only requests that arrived through one of these hosts
    # (Firebase Hosting's X-Forwarded-Host), so the admin API is not reachable through
    # the raw Cloud Run URL.
    admin_hosts: list[str] = []

    # Database provider: exactly one source of truth.
    database_provider: Literal["firestore", "postgresql"] = "firestore"
    database_url: str = ""  # postgresql+psycopg://... when database_provider=postgresql

    # First-run installation. A setup code lets the installer prove control of the server
    # when Google project-ownership verification is not available (emulators, CI).
    admin_setup_code: str = ""
    install_lock_minutes: int = 30

    # Encryption key (base64, 32 bytes) for provider secrets stored in the database.
    # In production inject it from Secret Manager; never commit it.
    secrets_encryption_key: str = ""
    secret_store: Literal["database", "secret_manager"] = "database"

    # Limits
    max_body_bytes: int = 12 * 1024 * 1024
    max_upload_bytes: int = 10 * 1024 * 1024
    rate_limit_per_minute: int = 240

    # Optional integrations (enabled when configured)
    ga4_property_id: str = ""

    @property
    def bucket(self) -> str:
        return self.storage_bucket or f"{self.firebase_project_id}.firebasestorage.app"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
