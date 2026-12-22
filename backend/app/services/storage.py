"""Uploads to Firebase Cloud Storage.

- File type is decided from the file's bytes (magic numbers), not the client's filename or
  Content-Type. SVG is not accepted (it can carry script).
- Objects get random paths: `<kind>/<yyyy>/<mm>/<uuid>.<ext>`.
- Metadata is recorded in `assets/{id}`; binaries never go into the database.
- Public assets (branding, published feed images) get a Firebase download-token URL; private
  ones are only served through the authenticated API.
"""

from __future__ import annotations

import os
import urllib.parse
import uuid
from datetime import UTC, datetime

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import NotFound, ValidationFailed
from app.repositories.base import Database

COLLECTION = "assets"

SIGNATURES: list[tuple[bytes, int, str, str]] = [
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "png"),
    (b"\xff\xd8\xff", 0, "image/jpeg", "jpg"),
    (b"GIF87a", 0, "image/gif", "gif"),
    (b"GIF89a", 0, "image/gif", "gif"),
    (b"\x00\x00\x01\x00", 0, "image/x-icon", "ico"),
    (b"%PDF-", 0, "application/pdf", "pdf"),
]

KINDS: dict[str, set[str]] = {
    "branding": {"image/png", "image/jpeg", "image/webp", "image/x-icon"},
    "avatar": {"image/png", "image/jpeg", "image/webp"},
    "feed": {"image/png", "image/jpeg", "image/webp", "image/gif"},
    "attachment": {"image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf"},
    "ai": {"image/png", "image/jpeg", "image/webp"},
}


def sniff(head: bytes) -> tuple[str, str]:
    for sig, offset, mime, ext in SIGNATURES:
        if head[offset:offset + len(sig)] == sig:
            return mime, ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp"
    raise ValidationFailed("Unsupported file type. Use PNG, JPEG, WebP, GIF or PDF.", code="unsupported_file")


def download_url(path: str, token: str) -> str:
    bucket = get_settings().bucket
    emu = os.environ.get("FIREBASE_STORAGE_EMULATOR_HOST") or os.environ.get("STORAGE_EMULATOR_HOST", "").replace("http://", "")
    base = f"http://{emu}" if emu else "https://firebasestorage.googleapis.com"
    return f"{base}/v0/b/{bucket}/o/{urllib.parse.quote(path, safe='')}?alt=media&token={token}"


class _Uploader:
    """Indirection so tests can capture uploads without Cloud Storage."""

    def put(self, path: str, data: bytes, mime: str, token: str) -> None:
        from app.integrations.firebase.client import bucket

        blob = bucket().blob(path)
        blob.metadata = {"firebaseStorageDownloadTokens": token}
        blob.cache_control = "public, max-age=31536000" if token else "private, max-age=0"
        blob.upload_from_string(data, content_type=mime)

    def delete(self, path: str) -> None:
        from app.integrations.firebase.client import bucket

        blob = bucket().blob(path)
        if blob.exists():
            blob.delete()

    def read(self, path: str) -> bytes:
        from app.integrations.firebase.client import bucket

        return bucket().blob(path).download_as_bytes()


uploader = _Uploader()


def store_bytes(db: Database, data: bytes, *, kind: str, uploaded_by: str, filename: str = "",
                public: bool = False, related: str = "") -> dict:
    if kind not in KINDS:
        raise ValidationFailed("Unknown upload kind.")
    if len(data) > get_settings().max_upload_bytes:
        raise ValidationFailed("The file is too large.", code="file_too_large")
    if not data:
        raise ValidationFailed("The file is empty.")
    mime, ext = sniff(data[:16])
    if mime not in KINDS[kind]:
        raise ValidationFailed("This file type isn't allowed here.", code="unsupported_file")
    now = datetime.now(UTC)
    asset_id = uuid.uuid4().hex
    path = f"{kind}/{now:%Y/%m}/{asset_id}.{ext}"
    token = uuid.uuid4().hex if public else ""
    uploader.put(path, data, mime, token)
    url = download_url(path, token) if public else ""
    return db.repo(COLLECTION).create({
        "kind": kind, "path": path, "mimeType": mime, "size": len(data), "originalName": (filename or "")[:200],
        "uploadedBy": uploaded_by, "public": public, "url": url, "related": related,
    }, asset_id)


async def save_upload(db: Database, file: UploadFile, *, kind: str, uploaded_by: str, public: bool = False,
                      related: str = "") -> dict:
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    return store_bytes(db, data, kind=kind, uploaded_by=uploaded_by, filename=file.filename or "", public=public,
                       related=related)


def delete_asset(db: Database, asset_id: str) -> None:
    asset = db.repo(COLLECTION).get(asset_id)
    if not asset:
        raise NotFound("File not found.")
    uploader.delete(asset["path"])
    db.repo(COLLECTION).delete(asset_id)
