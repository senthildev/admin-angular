"""Permission catalog and default roles.

A permission is "<module>.<action>". The catalog is code-defined (so the backend can rely on
it); roles are stored in the `roles` collection and editable, except that protected system
roles keep their minimum permissions.
"""

from __future__ import annotations

MODULES: dict[str, dict] = {
    "dashboard": {"label": "Dashboard", "actions": ["view", "export"]},
    "users": {"label": "Users", "actions": ["view", "create", "edit", "delete", "export"]},
    "roles": {"label": "Roles & Permissions", "actions": ["view", "create", "edit", "delete"]},
    "feeds": {"label": "Feeds", "actions": ["view", "create", "edit", "delete", "publish", "export"]},
    "channel": {"label": "Channel", "actions": ["view", "create", "edit", "delete", "manage_settings"]},
    "payment": {"label": "Payment", "actions": ["view", "edit", "export", "manage_settings"]},
    "profile": {"label": "Profile", "actions": ["view", "edit"]},
    "security": {"label": "Security", "actions": ["view", "edit"]},
    "subscription": {"label": "Subscription", "actions": ["view", "edit", "manage_settings"]},
    "website_settings": {"label": "Website Settings", "actions": ["view", "edit", "manage_settings"]},
    "backup_settings": {"label": "Backup Settings", "actions": ["view", "create", "delete", "manage_settings"]},
    "ai": {"label": "AI Model", "actions": ["view", "create", "edit", "manage_settings"]},
    "audit": {"label": "Audit log", "actions": ["view", "export"]},
    "features": {"label": "Feature Settings", "actions": ["view", "manage_settings"]},
    "api": {"label": "API & Integrations", "actions": ["view", "create", "edit", "delete"]},
}

ALL_PERMISSIONS: list[str] = [f"{m}.{a}" for m, spec in MODULES.items() for a in spec["actions"]]

SELF_SERVICE = ["profile.view", "profile.edit", "security.view", "security.edit", "subscription.view"]

SUPER_ADMIN = "super_admin"


def _all_except(*prefixes: str) -> list[str]:
    return [p for p in ALL_PERMISSIONS if not p.startswith(prefixes)]


DEFAULT_ROLES: list[dict] = [
    {"id": SUPER_ADMIN, "name": "Super Admin", "description": "Full access, including roles and system settings.",
     "permissions": ALL_PERMISSIONS, "system": True, "protected": True, "rank": 100},
    {"id": "admin", "name": "Admin", "description": "Manages users, content, channels and payments.",
     "permissions": _all_except("roles.delete", "backup_settings.delete"), "system": True, "protected": False, "rank": 80},
    {"id": "editor", "name": "Editor", "description": "Creates and publishes feeds and events.",
     "permissions": ["dashboard.view", "feeds.view", "feeds.create", "feeds.edit", "feeds.publish", "ai.view", *SELF_SERVICE],
     "system": True, "protected": False, "rank": 50},
    {"id": "support_agent", "name": "Support Agent", "description": "Helps users and sends messages.",
     "permissions": ["dashboard.view", "users.view", "users.edit", "channel.view", "channel.create", *SELF_SERVICE],
     "system": True, "protected": False, "rank": 40},
    {"id": "analyst", "name": "Analyst", "description": "Read-only dashboards and exports.",
     "permissions": ["dashboard.view", "dashboard.export", "users.view", "feeds.view", "payment.view",
                     "payment.export", "audit.view", *SELF_SERVICE], "system": True, "protected": False, "rank": 30},
    {"id": "user", "name": "User", "description": "End users of the product (no console access).",
     "permissions": SELF_SERVICE, "system": True, "protected": True, "rank": 0},
]

ROLE_IDS = {r["id"] for r in DEFAULT_ROLES}

#: Roles that may sign in to the admin console (has at least one non-self-service permission).
CONSOLE_PERMISSION = "dashboard.view"


def validate_permissions(perms: list[str]) -> list[str]:
    unknown = sorted(set(perms) - set(ALL_PERMISSIONS))
    if unknown:
        from app.core.exceptions import ValidationFailed

        raise ValidationFailed("Unknown permissions.", details={"unknown": unknown})
    return sorted(set(perms), key=ALL_PERMISSIONS.index)
