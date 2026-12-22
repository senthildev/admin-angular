from fastapi import APIRouter

router = APIRouter(tags=["webhooks"])

from app.api.routes import webhooks_channels  # noqa: E402

router.include_router(webhooks_channels.router)
from app.api.routes import webhooks_payments  # noqa: E402

router.include_router(webhooks_payments.router)
