"""Cloud Tasks / Cloud Scheduler callbacks. Only active with TASK_MODE=cloud_tasks; each call
must carry a Google OIDC token issued to TASKS_SERVICE_ACCOUNT for this URL."""

import os

from fastapi import APIRouter, Header, Request

from app.core.exceptions import Forbidden, NotFound
from app.services import tasks

router = APIRouter(prefix="/tasks", tags=["tasks"], include_in_schema=False)


def _verify(authorization: str | None, audience: str) -> None:
    if os.environ.get("TASK_MODE") != "cloud_tasks":
        raise NotFound("Not found.")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Forbidden("Missing task credentials.")
    from google.auth.transport import requests as gat
    from google.oauth2 import id_token

    try:
        info = id_token.verify_oauth2_token(authorization[7:], gat.Request(), audience=audience)
    except ValueError as exc:
        raise Forbidden("Invalid task credentials.") from exc
    if info.get("email") != os.environ.get("TASKS_SERVICE_ACCOUNT"):
        raise Forbidden("Unexpected task caller.")


@router.post("/{name}")
async def run(name: str, request: Request, authorization: str | None = Header(default=None)) -> dict:
    _verify(authorization, f"{os.environ.get('TASKS_TARGET_URL', '').rstrip('/')}/tasks/{name}")
    if name not in tasks.registered():
        raise NotFound("Unknown task.")
    payload = await request.json()
    result = tasks.run_now(name, payload if isinstance(payload, dict) else {})
    return {"ok": True, "result": result if isinstance(result, dict | list | str | int | None) else None}
