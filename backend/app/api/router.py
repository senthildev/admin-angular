"""All API routes, mounted under API_PREFIX."""

from fastapi import APIRouter

from app.api.routes import (
    ai,
    analytics,
    assets,
    audit,
    auth,
    backups,
    channels,
    dashboard,
    developer,
    features,
    feeds,
    health,
    install,
    messages,
    notifications,
    oauth,
    payments,
    profile,
    roles,
    search,
    security,
    site,
    subscriptions,
    tasks,
    users,
    webhooks,
    website_settings,
)

api_router = APIRouter()
for module in (health, install, auth, site, dashboard, users, roles, feeds, channels, messages, payments, webhooks,
               subscriptions, profile, security, website_settings, analytics, backups, notifications, search,
               assets, ai, audit, tasks, features, developer, oauth):
    api_router.include_router(module.router)
