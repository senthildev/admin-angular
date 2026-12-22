# Admin Console

A reusable, standalone admin panel for any Firebase product, served at `https://<site>/admin`.

- **Frontend:** Angular 22 + Angular Material 3 (`admin/frontend`)
- **Backend:** FastAPI on Python 3.14 (`backend/`)
- **Database:** Firestore (default) or PostgreSQL

Full docs live in [`admin/README.md`](admin/README.md) and [`admin/docs/`](admin/docs).

---

## Quick start (local)

```bash
# from the project root
(cd backend && uv sync)              # admin API, Python 3.14
(cd admin/frontend && npm install)   # Node ≥ 24.15
./admin/scripts/dev.sh               # emulators + API :8090 + console http://localhost:4300/admin
```

On the emulators, verify ownership in the setup wizard with the code `local-setup-code-1234` (set in `admin/scripts/dev.sh`).

Tests:

- Backend: `cd backend && uv run pytest` (add `-m "integration or not integration"` with the Firestore emulator running)
- Frontend: `cd admin/frontend && npx ng test --watch=false`

---

## UI screens

Routes are relative to `/admin`.

### Public / setup

| Route | Screen | Purpose |
|---|---|---|
| `/install` | Install wizard | First launch only. Connects Firebase (paste web config, or sign in with Google to pick/create a project), verifies ownership, creates the Super Admin, sets project name/logo/email/phone. Locked once installed. |
| `/login` | Sign in | Username/password login. No sign-up. |
| `/login/verify` | Two-step verification | TOTP code entry when 2FA is enabled. |
| `/forgot-password` | Reset password | Password recovery. |

### Admin shell (requires sign-in)

Sidebar navigation has six top-level entries: Dashboard, Users, Feeds, Channel, Payment, Settings. Each entry is hidden if the user lacks the matching permission or the module is switched off in Feature Settings.

| Route | Screen | Purpose |
|---|---|---|
| `/dashboard` | Dashboard | Greeting, date-range picker, trend charts (website visits, new registrations, active vs inactive users, content published, traffic sources), recently joined users, upcoming activities. Shows "Analytics not configured" until GA4 is set up. |
| `/users` | Users | List and manage admin/end users. |
| `/users/:id` | User detail | View and edit a single user. |
| `/users/roles` | Roles | Create and edit roles. |
| `/users/permissions` | Permissions | View the permission catalogue. |
| `/feeds` | Feeds | Content list: blogs, events, news and other feed types. |
| `/feeds/new` | New feed | Create a feed item. Guarded against losing unsaved changes. |
| `/feeds/:id` | Feed editor | Edit a feed item. |
| `/channels` | Channel | Tabs: **Email**, **SMS**, **WhatsApp**, **Voice**, **Templates**, **Campaign**. |
| `/payments` | Payments | Payment overview and list. |
| `/payments/transactions` | Transactions | Searchable transaction list. |
| `/payments/transactions/:id` | Transaction detail | Single transaction record. |
| `/payments/settings` | Payment settings | Configure gateways: Razorpay, Paytm, PhonePe, Stripe. |

### Settings

| Route | Screen | Purpose |
|---|---|---|
| `/settings/profile` | Profile | Edit the signed-in admin's own profile. |
| `/settings/security` | Security | Change password, optional TOTP two-factor authentication, sessions. |
| `/settings/subscription` | Subscription | Plan and subscription status. |
| `/settings/website` | Website Settings | Site identity and a live theme editor. Includes GA4 analytics configuration. |
| `/settings/backup` | Backup Settings | Backup configuration and backup history. |
| `/settings/ai` | AI Model | Choose text and image models across six providers (including OpenAI, Anthropic and Gemini). Sets system prompt, temperature, and monthly budget (USD). Includes cost estimates, observability and budget alerts. |
| `/settings/developers` | API & Integrations | API clients and integration keys. |
| `/settings/features` | Feature Settings | Switch whole modules on or off: Users, Feeds, Channel, Payment, Subscription, Website, Backup, AI Model, API & Integrations. |
| `/forbidden` | 403 page | Shown when the user lacks permission for a screen. |
| `**` | 404 page | Unknown routes. |

Logout is an action at the bottom of the Settings menu.

---

## Features

### Setup and access
- Guided install wizard with Firebase connection and ownership proof
- Username/password sign-in, optional TOTP two-factor authentication
- Password reset
- Role-based access control: roles and fine-grained permissions, enforced on every API endpoint
- Module on/off switches (Feature Settings) that hide navigation and block the related APIs

### Dashboard
- Date-range filtered analytics and trend charts
- Recently joined users and upcoming activities
- GA4 integration for website analytics

### Users and roles
- User list, detail view and management
- Role editor and permission catalogue

### Content (Feeds)
- Create, edit and list feed items (blogs, events, news, and similar)
- Unsaved-changes protection in the editor

### Messaging (Channel)
- Email, SMS, WhatsApp and Voice channels
- Reusable message templates
- Campaigns that send across channels

### Payments
- Gateways: Razorpay, Paytm, PhonePe, Stripe
- Transaction list and detail
- Gateway configuration and verified webhooks

### Website and site settings
- Site name, logo, contact details
- Live theme editor
- GA4 analytics configuration

### Backup
- Backup configuration and status

### AI
- Six model providers, with separate text and image model selection
- Per-model cost tracking, daily cost estimates and monthly budget alerts
- Threat detection and observability

### Developers and integrations
- API client management for external integrations

### Platform and security
- Server-side RBAC on every endpoint
- Audit log of admin actions
- Encrypted storage for provider secrets
- Rate limiting
- Verified inbound webhooks
- Background tasks: inline in development, Cloud Tasks in production

---

## API

The backend exposes 158 documented endpoints under `API_PREFIX` (`/admin/api/v1`). Modules: health, install, auth, site, dashboard, users, roles, feeds, channels, messages, payments, webhooks, subscriptions, profile, security, website settings, analytics, backups, notifications, search, assets, AI, audit, tasks, features, developer, and OAuth. See [`admin/docs/api.md`](admin/docs/api.md).

---

## Documentation

| Doc | Contents |
|---|---|
| [admin/README.md](admin/README.md) | Console overview and local setup |
| [admin/docs/architecture.md](admin/docs/architecture.md) | Structure, request lifecycle, install flow |
| [admin/docs/api.md](admin/docs/api.md) | Conventions and all endpoints |
| [admin/docs/database.md](admin/docs/database.md) | Collections, Firestore vs PostgreSQL |
| [admin/docs/security.md](admin/docs/security.md) | Auth, RBAC, secrets, uploads, webhooks |
| [admin/docs/deployment.md](admin/docs/deployment.md) | Hosting under `/admin`; API on Cloud Run `admin-panel-api` |
