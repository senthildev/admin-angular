# Architecture

A generic, standalone admin console that any product can host at `https://<site>/admin`.
It ships as two deployables plus configuration:

| Part | Tech | Where |
|---|---|---|
| Console (`frontend/`) | Angular 22 (standalone, signals, zoneless), Angular Material 3, CDK, Chart.js via ng2-charts, Firebase Web SDK (modular) | Firebase Hosting, under `/admin/` of the product's site |
| API (`backend/`) | FastAPI + Pydantic 2, Firebase Admin SDK, Python 3.14 | Cloud Run `admin-panel-api` |
| Data | Cloud Firestore (default) or PostgreSQL (Cloud SQL), behind one repository interface | the product's Firebase project |
| Files | Firebase Cloud Storage (metadata in `assets`) | the product's bucket |

```
Browser ──/admin/*──────────────▶ Firebase Hosting (static console)
   │
   └──/admin/api/v1/*──rewrite──▶ admin-panel-api (FastAPI, Cloud Run) ──Admin SDK──▶ Firestore | PostgreSQL
                                        │                        └─▶ Auth, Storage
                                        └─ adapters ─▶ SMTP · MSG91/Twilio · WhatsApp Cloud · Razorpay/Paytm/PhonePe/Stripe · GA4 · AI providers
```

## Principles

- **Generic first.** Nothing product-specific lives in code. Branding, theme, roles, plans,
  channels, gateways and AI models are data, created by the install wizard and edited in Settings.
- **Shared collections.** The console uses the product's own collections (no prefix). `users/{uid}`
  can be shared with your product's app: the console writes only its own fields (`ADMIN_FIELDS`)
  with merge semantics and never touches the app's own fields.
- **API-only privilege.** The browser never performs privileged operations against Firestore or
  providers. Every admin action goes through the API, which verifies the Firebase ID token,
  loads permissions from the database and enforces them (route guards in the UI are cosmetic).
- **Client-agnostic API.** Versioned (`/admin/api/v1`), typed with Pydantic, one error envelope,
  so web and mobile clients share it.

## Backend layout

```
backend/app/
  main.py            app factory, middleware (request id, body limit, rate limit, CORS, headers)
  api/router.py      mounts every route module
  api/routes/*.py    thin HTTP layer (validation, auth dependencies, status codes)
  core/              config, logging, exceptions, auth/permission dependencies
  services/*.py      business logic (install, auth, roles, users, feeds, channels, payments, ...)
  repositories/      base.Repository + firestore/ + postgresql/ implementations, factory
  integrations/      Firebase identity/client, email, sms, whatsapp, voice, payments, ai
  schemas/           Pydantic request/response models
```

## Frontend layout

```
frontend/src/app/
  core/        auth (AuthService), guards, interceptors, services (api, firebase, theme, site, notify), runtime config
  layout/      admin-shell (responsive sidenav), sidebar (6 entries + Settings submenu), topbar
               (search, theme, notifications, profile), footer, breadcrumbs
  shared/      page header, stat card, status chip, states, confirm dialog, chart
  features/    install, auth, dashboard, users (+roles/permissions), feeds, channels, payments,
               profile, security, subscription, website, backup, ai
```

## Request lifecycle

1. Interceptor adds `Authorization: Bearer <Firebase ID token>`, `X-Session-Id`, `X-Request-Id`.
2. `current_principal`: verify token (revocation checked) → `users/{uid}` → reject inactive →
   role → permissions (cached 30 s) → if TOTP is on, require a session whose second factor passed.
3. `require("module.action")` per route; services re-check resource-level rules (escalation,
   protected roles, last super admin…).
4. Sensitive operations write `auditLogs`; events create `notifications`.

## First-run installation

`systemSettings/install` moves `pending → claimed → installed`:
1. **Connect**: paste the Firebase web config (pre-filled from `/__/firebase/init.json` on
   Firebase Hosting). The API checks format, project match, API key, email/password provider,
   database and Admin SDK access. If it fails, the wizard can sign in with Google and list the
   user's Firebase projects or create one (Cloud Resource Manager + Firebase Management APIs,
   user's own OAuth token, never stored).
2. **Verify ownership**: Google account with IAM rights on the project (testIamPermissions), or
   the server's `ADMIN_SETUP_CODE`. Produces a short-lived install token (hash stored, 30 min lock).
3. **Admin account**: Firebase Auth email/password user, `super_admin` role (claim + `users` doc),
   `usernames/{username}` mapping, default roles seeded.
4. **Project details**: name, logo (Storage), support email/phone → Website Settings.
5. **Complete**: plans seeded, state `installed`; the wizard signs in and opens the dashboard.
   From then on `/admin` goes to the login page (no sign-up) and the install endpoints refuse to run.
