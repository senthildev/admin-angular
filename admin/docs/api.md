# API reference

Base URL: `https://<site>/admin/api/v1` (same origin as the console). Interactive docs at `/admin/api/v1/docs` outside production.

## Conventions

- **Auth:** `Authorization: Bearer <Firebase ID token>`; console clients also send `X-Session-Id` (from `/auth/login`). Public: `/health`, `/install/*`, `/site/public`, `/auth/login`, `/auth/password-reset`, `/feeds/public*`, `/webhooks/*` (signature-verified).
- **Permissions:** `module.action` (see `GET /permissions`); 401 = not signed in / session ended / second factor needed (`mfa_required`), 403 = missing permission.
- **Errors:** `{"error": {"code": "…", "message": "…", "requestId": "…", "details": …}}`; 422 `validation_failed` lists `details[].field`.
- **Pagination:** `?page=1&page_size=20` (max 100) → `{"items": [...], "pagination": {"page", "page_size", "total_items", "total_pages"}}`. Filter and sort fields are allow-listed per endpoint.
- **Clients:** the API is client-agnostic: the web console today, a mobile app later.

## API clients (mobile and partner apps)

Create clients in **Settings → API & Integrations → Clients**. Each client has an ID (`asc_…`), a secret
(`ass_…`, shown once, stored as a SHA-256 hash) and a set of permissions. Account, access-control and
credential permissions (`profile.*`, `security.*`, `roles.*`, `api.*`, `features.*`) can't be given to a client.

1. `POST /oauth/token` with `grant_type=client_credentials`, `client_id`, `client_secret` (JSON, form-encoded or
   HTTP Basic) → `{"access_token": "asat_…", "token_type": "Bearer", "expires_in": 3600, "scope": "…"}`.
2. Call any endpoint with `Authorization: Bearer asat_…`. The endpoint's own permission check applies, limited to
   the client's permissions; no `X-Session-Id` or two-factor step. Clients rank just above end users (rank 1).
3. Rotating the secret, deactivating or deleting the client, or adding permissions ends its live tokens.

`GET /developer/openapi` (needs `api.view`) returns the OpenAPI document annotated per operation with `x-auth`
(`public` | `signed-in` | `permission`), `x-permissions`, `x-permissions-any` and `x-api-clients`. The console renders
it in the **API reference** tab; it works in production, where the public `/docs` page is off.

## Feature settings

`GET/PUT /settings/features` (`features.view` / `features.manage_settings`) switch console modules on or off
(`users`, `feeds`, `channel`, `payment`, `subscription`, `website`, `backup`, `ai`, `api`). `GET /auth/me` returns the
state as `features`; a module that's off is hidden from the side menu and its routes redirect to the dashboard.
Its API endpoints keep working.

## Endpoints (158)

### ai

| Method | Path | Summary |
|---|---|---|
| GET | `/ai/budget` | Get Budget |
| PUT | `/ai/budget` | Put Budget |
| GET | `/ai/config` | Get Config |
| PUT | `/ai/config` | Put Config |
| POST | `/ai/generate/image` | Generate Image |
| POST | `/ai/generate/text` | Generate Text |
| GET | `/ai/insights` | Get Insights |
| POST | `/ai/insights/{kind}` | Create Insight |
| GET | `/ai/observability` | Get Observability |
| GET | `/ai/providers` | Providers |
| DELETE | `/ai/providers/{provider_id}/key` | Delete Key |
| PUT | `/ai/providers/{provider_id}/key` | Put Key |
| GET | `/ai/providers/{provider_id}/models` | Provider Models |
| POST | `/ai/test` | Test Model |
| GET | `/ai/threats` | Threat Findings |
| POST | `/ai/threats/scan` | Threat Scan |
| PATCH | `/ai/threats/{finding_id}` | Update Finding |

### analytics

| Method | Path | Summary |
|---|---|---|
| GET | `/analytics/devices` | Devices |
| GET | `/analytics/geo` | Geo |
| GET | `/analytics/overview` | Overview |
| GET | `/analytics/pages` | Pages |
| GET | `/analytics/status` | Status |
| GET | `/analytics/traffic` | Traffic |

### assets

| Method | Path | Summary |
|---|---|---|
| GET | `/assets` | List Assets |
| POST | `/assets` | Upload |
| POST | `/assets/cleanup` | Cleanup |
| DELETE | `/assets/{asset_id}` | Delete Asset |
| GET | `/assets/{asset_id}` | Get Asset |
| GET | `/assets/{asset_id}/content` | Content |

### audit

| Method | Path | Summary |
|---|---|---|
| GET | `/audit` | List Audit |

### auth

| Method | Path | Summary |
|---|---|---|
| POST | `/auth/login` | Login |
| POST | `/auth/logout` | Logout |
| GET | `/auth/me` | Me |
| POST | `/auth/mfa/verify` | Verify Mfa |
| POST | `/auth/password-reset` | Password Reset |

### backups

| Method | Path | Summary |
|---|---|---|
| GET | `/backups` | List Backups |
| POST | `/backups` | Create |
| GET | `/backups/catalog` | Catalog |
| PUT | `/backups/settings` | Save Settings |
| DELETE | `/backups/{backup_id}` | Delete |
| GET | `/backups/{backup_id}` | Get Backup |
| GET | `/backups/{backup_id}/download` | Download |
| POST | `/backups/{backup_id}/restore` | Restore |

### channels

| Method | Path | Summary |
|---|---|---|
| GET | `/channels` | List Channels |
| POST | `/channels/templates` | Create Template |
| GET | `/channels/templates/list` | List Templates |
| POST | `/channels/templates/preview` | Preview Template |
| DELETE | `/channels/templates/{template_id}` | Delete Template |
| PUT | `/channels/templates/{template_id}` | Update Template |
| PUT | `/channels/{channel}` | Save Channel |
| POST | `/channels/{channel}/test` | Test Channel |

### dashboard

| Method | Path | Summary |
|---|---|---|
| GET | `/dashboard/charts` | Charts |
| GET | `/dashboard/recent-users` | Recent Users |
| GET | `/dashboard/summary` | Summary |
| GET | `/dashboard/upcoming` | Upcoming |

### feeds

| Method | Path | Summary |
|---|---|---|
| GET | `/feeds` | List Feeds |
| POST | `/feeds` | Create |
| POST | `/feeds/bulk` | Bulk |
| POST | `/feeds/preview` | Preview |
| GET | `/feeds/public` | Public List |
| GET | `/feeds/public/{slug}` | Public Get |
| POST | `/feeds/publish-due` | Publish Due |
| DELETE | `/feeds/{feed_id}` | Delete |
| GET | `/feeds/{feed_id}` | Get Feed |
| PATCH | `/feeds/{feed_id}` | Update |
| POST | `/feeds/{feed_id}/archive` | Archive |
| POST | `/feeds/{feed_id}/publish` | Publish |
| POST | `/feeds/{feed_id}/schedule` | Schedule |
| POST | `/feeds/{feed_id}/unpublish` | Unpublish |

### health

| Method | Path | Summary |
|---|---|---|
| GET | `/health` | Health |
| GET | `/health/ready` | Ready |

### install

| Method | Path | Summary |
|---|---|---|
| POST | `/install/admin` | Create Admin |
| POST | `/install/branding` | Branding |
| POST | `/install/claim` | Claim |
| POST | `/install/complete` | Complete |
| POST | `/install/logo` | Upload Logo |
| GET | `/install/status` | Status |
| POST | `/install/verify-config` | Verify Config |

### messages

| Method | Path | Summary |
|---|---|---|
| GET | `/messages` | History |
| POST | `/messages` | Create |
| POST | `/messages/estimate` | Estimate |
| POST | `/messages/preview` | Preview |
| GET | `/messages/recipients` | Recipients |
| POST | `/messages/test` | Test Send |
| GET | `/messages/{campaign_id}` | Detail |
| POST | `/messages/{campaign_id}/cancel` | Cancel |
| GET | `/messages/{campaign_id}/deliveries` | Deliveries |

### notifications

| Method | Path | Summary |
|---|---|---|
| GET | `/notifications` | List Notifications |
| POST | `/notifications/read-all` | Read All |
| GET | `/notifications/unread-count` | Unread Count |
| POST | `/notifications/{notification_id}/read` | Read |

### payments

| Method | Path | Summary |
|---|---|---|
| GET | `/payments/settings` | Get Settings  |
| PUT | `/payments/settings/{gateway}` | Put Settings |
| POST | `/payments/settings/{gateway}/test` | Test Gateway |
| GET | `/payments/summary` | Summary |
| GET | `/payments/transactions` | List Transactions |
| GET | `/payments/transactions/export` | Export |
| GET | `/payments/transactions/{tx_id}` | Get Transaction |
| POST | `/payments/transactions/{tx_id}/refund` | Refund |

### profile

| Method | Path | Summary |
|---|---|---|
| GET | `/profile` | Get Profile |
| PATCH | `/profile` | Update Profile |
| POST | `/profile/deactivate` | Deactivate |
| POST | `/profile/email` | Change Email |
| POST | `/profile/email/confirm` | Confirm Email |
| DELETE | `/profile/photo` | Delete Photo |
| POST | `/profile/photo` | Upload Photo |
| PATCH | `/profile/preferences` | Update Preferences |

### roles

| Method | Path | Summary |
|---|---|---|
| GET | `/permissions` | Permissions |
| GET | `/roles` | List Roles |
| POST | `/roles` | Create Role |
| DELETE | `/roles/{role_id}` | Delete Role |
| GET | `/roles/{role_id}` | Get Role |
| PATCH | `/roles/{role_id}` | Update Role |

### search

| Method | Path | Summary |
|---|---|---|
| GET | `/search` | Search |

### security

| Method | Path | Summary |
|---|---|---|
| GET | `/security` | Overview |
| POST | `/security/2fa/disable` | Disable 2Fa |
| POST | `/security/2fa/enable` | Enable 2Fa |
| POST | `/security/2fa/recovery-codes` | Recovery Codes |
| POST | `/security/2fa/setup` | Setup 2Fa |
| POST | `/security/email/verification` | Send Verification |
| POST | `/security/password` | Change Password |
| POST | `/security/password/reset-email` | Reset Email |
| POST | `/security/phone/send-otp` | Send Otp |
| POST | `/security/phone/verify-otp` | Verify Otp |
| GET | `/security/sessions` | Sessions |
| POST | `/security/sessions/revoke-others` | Revoke Others |
| DELETE | `/security/sessions/{session_id}` | Revoke |

### site

| Method | Path | Summary |
|---|---|---|
| GET | `/site/public` | Public |

### subscriptions

| Method | Path | Summary |
|---|---|---|
| POST | `/subscriptions/cancel` | Cancel |
| POST | `/subscriptions/checkout` | Checkout |
| GET | `/subscriptions/current` | Current |
| GET | `/subscriptions/history` | History |
| GET | `/subscriptions/invoices/{invoice_id}` | Invoice |
| GET | `/subscriptions/plans` | Plans |
| POST | `/subscriptions/plans` | Create Plan |
| DELETE | `/subscriptions/plans/{plan_id}` | Delete Plan |
| PATCH | `/subscriptions/plans/{plan_id}` | Update Plan |

### users

| Method | Path | Summary |
|---|---|---|
| GET | `/users` | List Users |
| POST | `/users` | Create |
| POST | `/users/bulk` | Bulk |
| GET | `/users/export` | Export |
| GET | `/users/summary` | Summary |
| POST | `/users/sync` | Sync |
| DELETE | `/users/{uid}` | Delete |
| GET | `/users/{uid}` | Get User |
| PATCH | `/users/{uid}` | Update |
| POST | `/users/{uid}/notify` | Send Notification |
| POST | `/users/{uid}/role` | Assign Role |
| POST | `/users/{uid}/status` | Set Status |

### webhooks

| Method | Path | Summary |
|---|---|---|
| GET | `/webhooks/channels/meta` | Meta Verify |
| POST | `/webhooks/channels/meta` | Meta Callback |
| POST | `/webhooks/channels/msg91` | Msg91 Callback |
| POST | `/webhooks/channels/twilio` | Twilio Callback |
| POST | `/webhooks/payments/{gateway}` | Receive |

### website settings

| Method | Path | Summary |
|---|---|---|
| GET | `/settings/website` | Get Settings |
| PUT | `/settings/website` | Save Settings |
| POST | `/settings/website/assets` | Upload Asset |
| GET | `/settings/website/presets` | Presets |

