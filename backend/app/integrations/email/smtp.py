"""SMTP email adapter (any provider: Gmail/Workspace, SES, SendGrid SMTP, Zoho…)."""

from __future__ import annotations

import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.core.exceptions import ProviderError

TIMEOUT = 15


def _connect(host: str, port: int, encryption: str) -> smtplib.SMTP:
    try:
        if encryption == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
            server.ehlo()
            if encryption == "starttls":
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
        return server
    except (OSError, smtplib.SMTPException) as exc:
        raise ProviderError(f"Could not connect to {host}:{port} ({type(exc).__name__}).", code="smtp_connect_failed") from exc


def _login(server: smtplib.SMTP, username: str, password: str) -> None:
    if not username:
        return
    try:
        server.login(username, password)
    except smtplib.SMTPAuthenticationError as exc:
        raise ProviderError("The SMTP server rejected the username or password.", code="smtp_auth_failed") from exc
    except smtplib.SMTPException as exc:
        raise ProviderError(f"SMTP login failed ({type(exc).__name__}).", code="smtp_auth_failed") from exc


def test_connection(cfg: dict, password: str) -> str:
    server = _connect(cfg["host"], int(cfg["port"]), cfg.get("encryption", "starttls"))
    try:
        _login(server, cfg.get("username", ""), password)
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass
    return f"Connected to {cfg['host']}:{cfg['port']}"


def send(cfg: dict, password: str, *, to: str, subject: str, html: str, text: str = "") -> str:
    msg = EmailMessage()
    msg["From"] = formataddr((cfg.get("senderName") or "", cfg["senderEmail"]))
    msg["To"] = to
    msg["Subject"] = subject
    if cfg.get("replyTo"):
        msg["Reply-To"] = cfg["replyTo"]
    domain = cfg["senderEmail"].split("@")[-1] or "localhost"
    message_id = make_msgid(idstring=uuid.uuid4().hex[:12], domain=domain)
    msg["Message-ID"] = message_id
    msg.set_content(text or "This message needs an HTML-capable email client.")
    msg.add_alternative(html, subtype="html")
    server = _connect(cfg["host"], int(cfg["port"]), cfg.get("encryption", "starttls"))
    try:
        _login(server, cfg.get("username", ""), password)
        server.send_message(msg)
    except smtplib.SMTPRecipientsRefused as exc:
        raise ProviderError("The SMTP server refused the recipient address.", code="smtp_recipient_refused") from exc
    except smtplib.SMTPException as exc:
        raise ProviderError(f"Sending failed ({type(exc).__name__}).", code="smtp_send_failed") from exc
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass
    return message_id.strip("<>")
