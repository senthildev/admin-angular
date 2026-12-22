"""OAuth 2.0 client-credentials token endpoint for API clients (mobile and partner apps)."""

import base64
import binascii

from fastapi import APIRouter, Depends, Request

from app.core.deps import db_dep
from app.core.exceptions import ValidationFailed
from app.repositories.base import Database
from app.services import api_clients

router = APIRouter(prefix="/oauth", tags=["oauth"])


@router.post("/token")
async def token(request: Request, db: Database = Depends(db_dep)) -> dict:
    """Exchange an API client's ID and secret for a 1-hour access token.

    Send `grant_type=client_credentials` with `client_id` and `client_secret`, either as a JSON body,
    as `application/x-www-form-urlencoded` (standard OAuth 2.0), or with HTTP Basic auth
    (`Authorization: Basic base64(client_id:client_secret)`). Then call the API with
    `Authorization: Bearer <access_token>`. Tokens expire after `expires_in` seconds; request a new one.
    """
    ctype = request.headers.get("content-type", "")
    if "application/json" in ctype:
        try:
            body = await request.json()
        except ValueError as exc:
            raise ValidationFailed("The request body isn't valid JSON.") from exc
        body = body if isinstance(body, dict) else {}
    else:
        body = dict(await request.form())
    client_id, client_secret = str(body.get("client_id") or ""), str(body.get("client_secret") or "")
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic ") and not client_id:
        try:
            client_id, _, client_secret = base64.b64decode(auth[6:].strip()).decode().partition(":")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ValidationFailed("Malformed Basic authorization header.") from exc
    if str(body.get("grant_type") or "client_credentials") != "client_credentials":
        raise ValidationFailed("Only grant_type=client_credentials is supported.", code="unsupported_grant_type")
    if not client_id or not client_secret:
        raise ValidationFailed("Send client_id and client_secret.", code="invalid_request")
    return api_clients.issue_token(db, client_id, client_secret)
