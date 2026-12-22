from app.integrations.payments.base import GATEWAYS, Gateway
from app.integrations.payments.paytm import Paytm
from app.integrations.payments.phonepe import PhonePe
from app.integrations.payments.razorpay import Razorpay
from app.integrations.payments.stripe import Stripe

ADAPTERS: dict[str, Gateway] = {
    "razorpay": Razorpay(),
    "paytm": Paytm(),
    "phonepe": PhonePe(),
    "stripe": Stripe(),
}

__all__ = ["ADAPTERS", "GATEWAYS"]
