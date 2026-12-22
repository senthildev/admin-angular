"""Cyber-attack detection.

Deterministic rules run first over the audit log, sessions and rate-limit counters, so the scan
works with no AI provider at all. When the `threat_detection` feature is routed to a provider,
the model triages the findings (it sees rule names, counts and masked IPs only).

Findings are upserted in `securityFindings` with a stable ID per rule + subject + day, so
rescans update rather than duplicate. Scans are recorded in `securityScans`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.exceptions import AppError
from app.repositories.base import Database, Filter
from app.services import notifications, website
from app.services.ai import gateway
from app.services.ai.util import aware

logger = logging.getLogger("admin.ai.threats")

FINDINGS = "securityFindings"
SCANS = "securityScans"
SCAN = 5000
SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}

#: Thresholds per scan window (default 24 h).
FAILED_LOGINS_IP_HIGH, FAILED_LOGINS_IP_CRITICAL = 10, 50
FAILED_LOGINS_TOTAL_MEDIUM = 25
MFA_FAILURES_HIGH = 5
ODD_HOUR_ACTIONS_MEDIUM = 5
RATE_LIMIT_KEYS_MEDIUM = 3


def mask_ip(ip: str) -> str:
    if not ip:
        return ""
    if ":" in ip:
        return ":".join(ip.split(":")[:3]) + ":…"
    parts = ip.split(".")
    return ".".join(parts[:3] + ["x"]) if len(parts) == 4 else "…"


def _fid(rule: str, subject: str) -> str:
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    return hashlib.sha256(f"{rule}|{subject}|{day}".encode()).hexdigest()[:24]


def _finding(rule: str, subject: str, severity: str, title: str, evidence: dict, action: str) -> dict:
    return {"id": _fid(rule, subject), "rule": rule, "severity": severity, "title": title, "evidence": evidence,
            "recommendedAction": action, "status": "open"}


def detect(db: Database, hours: int = 24) -> tuple[list[dict], dict]:
    since = datetime.now(UTC) - timedelta(hours=hours)
    audit = db.repo("auditLogs").scan([Filter("createdAt", ">=", since)], order_by="createdAt", descending=True, limit=SCAN)
    findings: list[dict] = []

    failed = [a for a in audit if a.get("action") == "auth.login_failed"]
    by_ip = Counter(a.get("ip", "") for a in failed if a.get("ip"))
    for ip, n in by_ip.items():
        if n >= FAILED_LOGINS_IP_HIGH:
            sev = "critical" if n >= FAILED_LOGINS_IP_CRITICAL else "high"
            findings.append(_finding("brute_force_ip", ip, sev, f"{n} failed sign-ins from one IP address",
                                     {"ip": mask_ip(ip), "attempts": n, "windowHours": hours},
                                     "Block this IP range at your load balancer or Cloud Armor, and check whether any account was accessed."))
    targets: Counter = Counter()
    for a in failed:
        target = (a.get("summary") or "").removeprefix("Failed sign-in for ").strip()
        if target:
            targets[target] += 1
    for target, n in targets.items():
        if n >= FAILED_LOGINS_IP_HIGH:
            findings.append(_finding("credential_stuffing_account", target, "high",
                                     f"{n} failed sign-ins for one account", {"account": target[:60], "attempts": n},
                                     "Ask the account owner to change the password and turn on two-factor authentication."))
    if len(failed) >= FAILED_LOGINS_TOTAL_MEDIUM and not any(f["rule"] == "brute_force_ip" for f in findings):
        findings.append(_finding("failed_login_spike", "all", "medium", f"{len(failed)} failed sign-ins in {hours} h",
                                 {"attempts": len(failed), "distinctIps": len(by_ip)},
                                 "Spread across many IPs: possible distributed attack. Consider enforcing two-factor authentication."))

    mfa = Counter(a.get("actorUid", "") for a in audit if a.get("action") == "auth.mfa_failed")
    for uid, n in mfa.items():
        if uid and n >= MFA_FAILURES_HIGH:
            findings.append(_finding("mfa_failures", uid, "high", f"{n} wrong two-factor codes for one account",
                                     {"uid": uid, "attempts": n},
                                     "The password may be compromised. Reset it and revoke the account's sessions."))

    tz_name = website.get(db)["branding"].get("timezone") or "UTC"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("UTC")
    odd: dict[str, list[str]] = defaultdict(list)
    for a in audit:
        created = aware(a.get("createdAt"))
        if not a.get("actorUid") or str(a.get("action", "")).startswith("auth.") or created is None:
            continue
        if 0 <= created.astimezone(tz).hour < 5:
            odd[a["actorUid"]].append(a.get("action", ""))
    for uid, actions in odd.items():
        if len(actions) >= ODD_HOUR_ACTIONS_MEDIUM:
            findings.append(_finding("odd_hours_admin", uid, "medium",
                                     f"{len(actions)} admin actions between midnight and 5 am ({tz_name})",
                                     {"uid": uid, "actions": dict(Counter(actions).most_common(5))},
                                     "Confirm with the admin that this activity was theirs."))

    sessions = db.repo("sessions").scan([Filter("createdAt", ">=", since - timedelta(days=30))], limit=SCAN)
    recent = [s for s in sessions if (aware(s.get("createdAt")) or since) >= since and s.get("createdAt")]
    older = [s for s in sessions if s.get("createdAt") and aware(s.get("createdAt")) < since]
    known = {(s.get("uid"), s.get("browser"), s.get("os")) for s in older}
    seen_uids = {s.get("uid") for s in older}
    for s in recent:
        key = (s.get("uid"), s.get("browser"), s.get("os"))
        if s.get("uid") in seen_uids and key not in known:
            known.add(key)
            findings.append(_finding("new_device_login", f"{key}", "low", "Sign-in from a new browser or device",
                                     {"uid": s.get("uid"), "browser": s.get("browser"), "os": s.get("os"),
                                      "ip": mask_ip(s.get("ip", ""))},
                                     "Usually fine. If unexpected, revoke the session from Security settings."))

    limits = db.repo("rateLimits").scan([Filter("updatedAt", ">=", since)], limit=SCAN)
    saturated = [r for r in limits if int(r.get("count", 0) or 0) >= 8]
    if len(saturated) >= RATE_LIMIT_KEYS_MEDIUM:
        findings.append(_finding("rate_limit_saturation", "all", "medium",
                                 f"{len(saturated)} rate limits reached their cap",
                                 {"keys": len(saturated), "windowHours": hours},
                                 "Automated traffic is hitting sign-in or OTP endpoints; review traffic sources."))

    coverage = {"auditEvents": len(audit), "sessions": len(recent), "rateLimitKeys": len(limits),
                "httpErrorBursts": "not available: 401/403 responses are only in Cloud Logging, not the database"}
    findings.sort(key=lambda f: -SEVERITY_ORDER[f["severity"]])
    return findings, coverage


TRIAGE_SYSTEM = (
    "You are a security analyst. Given automatically detected findings for a web admin console, triage them. "
    "Be concrete and brief; do not invent evidence. Reply with JSON only: {\"summary\": string, "
    "\"priorities\": [string, up to 5]}."
)


def scan(db: Database, *, uid: str, hours: int = 24, use_ai: bool = True) -> dict:
    findings, coverage = detect(db, hours)
    repo = db.repo(FINDINGS)
    for f in findings:
        existing = repo.get(f["id"])
        status = existing.get("status", "open") if existing else "open"
        repo.upsert(f["id"], {**{k: v for k, v in f.items() if k != "id"}, "status": status, "lastSeenAt": datetime.now(UTC)})
        if not existing and SEVERITY_ORDER[f["severity"]] >= SEVERITY_ORDER["high"]:
            notifications.notify(db, title=f"Security: {f['title']}", body=f["recommendedAction"], type="security",
                                 route="/settings/ai", permission="security.view")
    triage, triage_error = None, ""
    if use_ai and findings:
        safe = [{"rule": f["rule"], "severity": f["severity"], "title": f["title"],
                 "evidence": {k: v for k, v in f["evidence"].items() if k not in ("uid", "account")}} for f in findings[:30]]
        try:
            result, call = gateway.run_text(db, uid=uid, feature="threat_detection", system=TRIAGE_SYSTEM,
                                            prompt=json.dumps({"windowHours": hours, "findings": safe}, sort_keys=True),
                                            max_tokens=800)
            from app.services.ai.insights import parse
            parsed = parse(result.text)
            triage = {"summary": parsed["summary"], "priorities": parsed["findings"] or parsed["recommendations"],
                      "provider": call["provider"], "model": call["model"]}
            try:
                data = json.loads(result.text[result.text.find("{"): result.text.rfind("}") + 1])
                triage["priorities"] = [str(x)[:300] for x in data.get("priorities", [])][:5] or triage["priorities"]
            except ValueError:
                pass
        except AppError as exc:  # rules-only mode when no provider is set up
            triage_error = exc.message
    counts = Counter(f["severity"] for f in findings)
    return db.repo(SCANS).create({"windowHours": hours, "findingCount": len(findings), "bySeverity": dict(counts),
                                  "coverage": coverage, "triage": triage, "triageError": triage_error,
                                  "mode": "ai" if triage else "rules", "createdBy": uid,
                                  "findingIds": [f["id"] for f in findings]})


def list_findings(db: Database, status: str = "", limit: int = 100) -> list[dict]:
    filters = [Filter("status", "==", status)] if status else []
    rows = db.repo(FINDINGS).scan(filters, order_by="updatedAt", descending=True, limit=limit)
    return sorted(rows, key=lambda f: (f.get("status") != "open", -SEVERITY_ORDER.get(f.get("severity", "info"), 0)))


def latest_scan(db: Database) -> dict | None:
    rows = db.repo(SCANS).scan(order_by="createdAt", descending=True, limit=1)
    return rows[0] if rows else None
