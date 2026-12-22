# Security

| Area | Implementation |
|---|---|
| Authentication | Firebase Auth. Sign-in checked by the API (username or email + password via Identity Toolkit), rate-limited per IP and identifier, failures audited. The browser signs in with a custom token (or, if the service account can't sign tokens, a normal email/password sign-in after the API verified the password). |
| Sessions | `sessions/{id}` per sign-in (`X-Session-Id`); revocable individually or "all others"; expire after 14 days. |
| Two-factor | Optional TOTP (pyotp). Off until verified; 10 single-use recovery codes stored as SHA-256 hashes; secret encrypted via the secret store. When on, every API call needs a session whose second factor passed. |
| Authorization | Permissions `module.action` from the role in the database (custom claims are a UI hint). Checked per route; resource rules in services: no granting permissions you lack, no managing roles ranked ≥ yours, protected system roles, last Super Admin can't be removed. |
| Installation | One-time; needs Google project-owner proof (IAM testIamPermissions with the installer's token) or the server setup code; short-lived install token (hash stored), lock against parallel installs; inert once installed. |
| Secrets | Never sent to the browser. Encrypted (AES-256-GCM, key from Secret Manager) in `secrets/` or stored in Secret Manager; config docs hold a reference and a masked hint. |
| Input/output | Pydantic models with `extra=forbid`, length limits, allow-listed filters and sort fields; HTML sanitised with nh3 (server) and DOMPurify (preview); theme colours are validated hex only (no CSS injection); contrast checked. |
| Uploads | Type from file bytes (no SVG), size limits, random paths, metadata in `assets`, private by default; public only for published media and branding. Storage rules deny direct client access. |
| Webhooks | Signature verification per provider, idempotent by event id, never trusting browser callbacks for payment state. |
| Transport & headers | HTTPS (Hosting), same-origin API, restrictive CORS, `nosniff`, `no-store` on API responses, request size limit, per-IP rate limit. |
| Logging | Structured JSON with request IDs; no tokens, passwords, OTPs, secrets or request bodies. Audit log for sensitive actions. |
| Backups | Configuration only by default, encrypted, SHA-256 integrity, never include secrets/tokens/OTPs/sessions; restore needs password re-auth. |
