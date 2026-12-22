"""Subscription plans (`subscriptionPlans`). Seeded once at install with example plans that
admins can edit; prices always come from the database."""

from app.repositories.base import Database

COLLECTION = "subscriptionPlans"

DEFAULT_PLANS = [
    {"id": "starter_basic", "name": "Starter Basic", "description": "For small teams getting started.",
     "currency": "INR", "prices": {"monthly": 999, "half_yearly": 5499, "annual": 9999},
     "features": ["Up to 3 admins", "Email channel", "Basic analytics"], "limits": {"admins": 3, "messagesPerMonth": 1000},
     "active": True, "sort": 1, "highlight": False},
    {"id": "pro_pack", "name": "Pro Pack", "description": "Growing products with multi-channel messaging.",
     "currency": "INR", "prices": {"monthly": 2999, "half_yearly": 16499, "annual": 29999},
     "features": ["Up to 15 admins", "Email, SMS and WhatsApp", "AI content assistant", "Advanced analytics"],
     "limits": {"admins": 15, "messagesPerMonth": 20000}, "active": True, "sort": 2, "highlight": True},
    {"id": "enterprise_plus", "name": "Enterprise Plus", "description": "Unlimited scale and priority support.",
     "currency": "INR", "prices": {"monthly": 9999, "half_yearly": 54999, "annual": 99999},
     "features": ["Unlimited admins", "All channels incl. voice", "AI analytics and threat detection", "Priority support"],
     "limits": {"admins": 0, "messagesPerMonth": 0}, "active": True, "sort": 3, "highlight": False},
]


def seed(db: Database) -> None:
    repo = db.repo(COLLECTION)
    for plan in DEFAULT_PLANS:
        if repo.get(plan["id"]) is None:
            repo.create({k: v for k, v in plan.items() if k != "id"}, plan["id"])
