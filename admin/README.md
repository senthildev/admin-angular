# Admin Console

A reusable, standalone admin panel for any Firebase product, served at `https://<site>/admin`.
Angular 22 + Angular Material 3 console, FastAPI (Python 3.14) API, Firestore (default) or PostgreSQL.

- **First launch** runs an install wizard: connect Firebase (paste the web config, or sign in with Google
  to pick/create a project), prove ownership, create the default Super Admin (username + password),
  set project name/logo/email/phone, land on the dashboard. Afterwards `/admin` opens the login page
  (no sign-up).
- **Modules:** Dashboard · Users (+ Roles & Permissions) · Feeds (blogs, events, news…) · Channel (Email,
  SMS, WhatsApp, Voice + campaigns) · Payment (Razorpay, Paytm, PhonePe, Stripe) · Settings (Profile,
  Security with optional TOTP 2FA, Subscription, Website Settings with live theme editor and GA4
  analytics, Backup, AI Model with 6 providers, observability, budgets and threat detection).
- **Security:** server-side RBAC on every endpoint, audit log, encrypted provider secrets, rate limits,
  verified webhooks. See [docs/security.md](docs/security.md).

| Doc | |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Structure, request lifecycle, install flow |
| [docs/api.md](docs/api.md) | Conventions and all endpoints |
| [docs/database.md](docs/database.md) | Collections, Firestore vs PostgreSQL |
| [docs/security.md](docs/security.md) | Auth, RBAC, secrets, uploads, webhooks |
| [docs/deployment.md](docs/deployment.md) | Hosting under /admin; API on Cloud Run `admin-panel-api` |

## Quick start (local)

```bash
# from the project root
(cd backend && uv sync)              # admin API, Python 3.14
(cd admin/frontend && npm install)   # Node ≥ 24.15
./admin/scripts/dev.sh               # emulators + API :8090 + console http://localhost:4300/admin
```


On the emulators, verify ownership in the setup wizard with the code `local-setup-code-1234` (set in
`scripts/dev.sh`).

Tests: `cd backend && uv run pytest` (add `-m "integration or not integration"` with the Firestore
emulator running) · `cd admin/frontend && npx ng test --watch=false`.
