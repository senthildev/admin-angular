"""Paytm (JS Checkout / Initiate Transaction API) with PaytmChecksum signatures:
signature = base64(AES-CBC(key=merchant key, iv="@@@@&&&&####$$$$", sha256(body + "|" + salt) + salt))."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import string
from urllib.parse import parse_qsl

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.integrations.payments.base import (
    Checkout,
    CheckoutRequest,
    InvalidSignature,
    RefundResult,
    TestResult,
    WebhookEvent,
    decimal_amount,
    make_client,
    minor_amount,
    provider_call,
)

IV = b"@@@@&&&&####$$$$"
HOSTS = {"test": "https://securegw-stage.paytm.in", "live": "https://securegw.paytm.in"}


def _aes(key: str, data: bytes, encrypt: bool) -> bytes:
    cipher = Cipher(algorithms.AES(key.encode()), modes.CBC(IV))
    if encrypt:
        padder = padding.PKCS7(128).padder()
        e = cipher.encryptor()
        return e.update(padder.update(data) + padder.finalize()) + e.finalize()
    d = cipher.decryptor()
    out = d.update(data) + d.finalize()
    unpad = padding.PKCS7(128).unpadder()
    return unpad.update(out) + unpad.finalize()


def generate_signature(body: str, key: str, salt: str | None = None) -> str:
    salt = salt or "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(4))
    hashed = hashlib.sha256(f"{body}|{salt}".encode()).hexdigest() + salt
    return base64.b64encode(_aes(key, hashed.encode(), True)).decode()


def verify_signature(body: str, key: str, checksum: str) -> bool:
    try:
        plain = _aes(key, base64.b64decode(checksum), False).decode()
    except Exception:
        return False
    salt = plain[-4:]
    return hmac.compare_digest(generate_signature(body, key, salt), checksum)


def params_string(params: dict) -> str:
    return "|".join(str(params[k]) if params[k] not in (None, "null") else "" for k in sorted(params))


class Paytm:
    name = "paytm"

    def test(self, cfg):
        cfg.need("merchantId", "merchantKey", "website")
        if len(cfg.secrets["merchantKey"]) not in (16, 24, 32):
            return TestResult(
                False, False, "The merchant key length looks wrong (expected 16, 24 or 32 characters)."
            )
        return TestResult(
            True, False, "Configuration looks valid. Paytm has no connection-test API; run a test payment."
        )

    def create_checkout(self, cfg, req: CheckoutRequest) -> Checkout:
        cfg.need("merchantId", "merchantKey", "website")
        mid, host = cfg.public["merchantId"], HOSTS[cfg.mode]
        body = {
            "requestType": "Payment",
            "mid": mid,
            "websiteName": cfg.public["website"],
            "orderId": req.transaction_id,
            "callbackUrl": req.callback_url or req.return_url,
            "txnAmount": {"value": decimal_amount(req.amount), "currency": req.currency},
            "userInfo": {"custId": req.customer_id or "admin"},
        }
        raw = json.dumps(body, separators=(",", ":"))
        payload = (
            '{"body":'
            + raw
            + ',"head":{"signature":"'
            + generate_signature(raw, cfg.secrets["merchantKey"])
            + '"}}'
        )
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{host}/theia/api/v1/initiateTransaction",
                    params={"mid": mid, "orderId": req.transaction_id},
                    content=payload,
                    headers={"Content-Type": "application/json"},
                ),
                "Paytm order",
            )
        data = r.json().get("body", {})
        if (data.get("resultInfo") or {}).get("resultStatus") != "S":
            from app.core.exceptions import ProviderError

            raise ProviderError(f"Paytm: {(data.get('resultInfo') or {}).get('resultMsg', 'order failed')}.")
        return Checkout(
            req.transaction_id,
            "form_post",
            {
                "action": f"{host}/theia/api/v1/showPaymentPage?mid={mid}&orderId={req.transaction_id}",
                "fields": {"mid": mid, "orderId": req.transaction_id, "txnToken": data["txnToken"]},
            },
        )

    def verify_webhook(self, cfg, body, headers) -> WebhookEvent:
        cfg.need("merchantKey")
        params = (
            dict(parse_qsl(body.decode(), keep_blank_values=True))
            if b"=" in body and not body.startswith(b"{")
            else json.loads(body)
        )
        checksum = params.pop("CHECKSUMHASH", "")
        if not checksum or not verify_signature(params_string(params), cfg.secrets["merchantKey"], checksum):
            raise InvalidSignature("Paytm checksum mismatch")
        status = params.get("STATUS", "")
        outcome = {"TXN_SUCCESS": "captured", "TXN_FAILURE": "failed", "PENDING": "pending"}.get(
            status, "ignored"
        )
        if params.get("REFUNDID") or params.get("REFUND_ID"):
            outcome = (
                "refunded"
                if status in ("TXN_SUCCESS", "SUCCESS")
                else "refund_failed"
                if status in ("TXN_FAILURE", "FAILURE")
                else "pending"
            )
        return WebhookEvent(
            event_id=f"paytm:{params.get('TXNID', '')}:{params.get('REFUNDID') or params.get('REFUND_ID') or status}",
            type=f"paytm.{status.lower()}",
            outcome=outcome,
            order_id=params.get("ORDERID", ""),
            transaction_id=params.get("ORDERID", ""),
            payment_id=params.get("TXNID", ""),
            amount=minor_amount(params["TXNAMOUNT"]) if params.get("TXNAMOUNT") else None,
            currency=params.get("CURRENCY", "INR"),
            method=params.get("PAYMENTMODE", ""),
            refund_id=params.get("REFUNDID") or params.get("REFUND_ID", ""),
            refund_amount=minor_amount(params["REFUNDAMOUNT"]) if params.get("REFUNDAMOUNT") else None,
            raw_summary={"status": status, "respcode": params.get("RESPCODE")},
        )

    def refund(self, cfg, *, payment_id, order_id, amount, refund_ref) -> RefundResult:
        cfg.need("merchantId", "merchantKey")
        body = {
            "mid": cfg.public["merchantId"],
            "txnType": "REFUND",
            "orderId": order_id,
            "txnId": payment_id,
            "refId": refund_ref,
            "refundAmount": decimal_amount(amount),
        }
        raw = json.dumps(body, separators=(",", ":"))
        payload = (
            '{"body":'
            + raw
            + ',"head":{"signature":"'
            + generate_signature(raw, cfg.secrets["merchantKey"])
            + '"}}'
        )
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{HOSTS[cfg.mode]}/refund/apply",
                    content=payload,
                    headers={"Content-Type": "application/json"},
                ),
                "Paytm refund",
            )
        data = r.json().get("body", {})
        return RefundResult(data.get("refundId", refund_ref), "pending")
