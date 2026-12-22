# Database

`DATABASE_PROVIDER` selects exactly one source of truth: `firestore` (default) or `postgresql`.
Services use `Repository` (`backend/app/repositories/base.py`): `get`, `get_many`, `list` (filters +
allow-listed sort + page/page_size + total), `scan` (bounded), `count`, `create`,
`create_if_absent` (atomic), `update` (merge), `upsert`, `delete`, `increment`, and
`Database.transaction`. The same contract test suite (`tests/test_repositories.py`) runs on both.

## Collections (camelCase, unprefixed, shared with the product)

| Collection | Owner | Notes |
|---|---|---|
| `users/{uid}` | shared | Console fields only (`ADMIN_FIELDS`): displayName, username, email, phone, gender, photoURL, role, status, emailVerified, phoneVerified, lastLoginAt, searchTokens, address…, preferences. Mobile app fields untouched. |
| `usernames/{username}` | console | `{uid}`; unique usernames for sign-in |
| `userSecurity/{uid}` | console | TOTP secret ref, recovery code hashes, passwordChangedAt (server-only; `users/{uid}` is owner-readable) |
| `sessions/{id}` | console | console sign-ins: device from UA, lastSeenAt, mfaVerified, revokedAt |
| `roles/{roleId}` | console | name, description, permissions[], rank, system, protected |
| `systemSettings/{install,website,subscription,…}` | console | private configuration |
| `publicConfig/site` | console → public | branding, theme, footer (world-readable by rules) |
| `auditLogs` | console | append-only |
| `notifications` | console | addressed to a uid or a permission |
| `rateLimits/{sha256}` | console + website | `expiresAt` (configure a TTL policy) |
| `assets/{id}` | console | Storage path, mime, size, uploader, related resource |
| `secrets/{ref}` | console | AES-GCM ciphertext when SECRET_STORE=database |
| feature collections | console | `feeds`, `channelConfigurations`, `messageTemplates`, `messageCampaigns`, `messageDeliveries`, `paymentGateways`, `paymentTransactions`, `paymentWebhookEvents`, `subscriptionPlans`, `subscriptionHistory`, `backups`, `otpCodes`, `aiConfigs`, `aiCalls`, `aiInsights`, `securityFindings`, `analyticsCache` |

Server timestamps: `createdAt` and `updatedAt` are always set by the repository.

## Firestore

- Security rules: every console collection is server-only (the product's catch-all deny); only
  `publicConfig/*` is public-read. The Admin SDK bypasses rules, so authorization happens in the API.
- Indexes: `infrastructure/firestore/indexes.json` (composite indexes for list filters + sort).
- Pagination: page/page_size with an aggregate `count()` for totals (admin lists are bounded,
  `page_size ≤ 100`). Use cursor pagination for very large exports (`scan` is bounded).
- TTL policies to configure: `rateLimits.expiresAt`, `otpCodes.expiresAt`, `sessions.expiresAt`.

## PostgreSQL alternative

- One table `documents (collection, id, data JSONB, created_at, updated_at)` with a GIN index
  on `data` (`migrations/versions/0001_documents.py`). Run `DATABASE_URL=... uv run alembic upgrade head`.
- Filters compile to JSONB expressions (`data->>'field'`, `@>` for array contains); transactions
  are SQL transactions; `update` locks the row (`SELECT … FOR UPDATE`).
- Differences: range filters on JSON fields scan the collection's rows (add expression indexes
  for hot fields); no realtime listeners (the console doesn't use them).
- Connect from Cloud Run/Functions with the Cloud SQL Python Connector or a private IP; never a
  public instance without authorised networks + SSL. Startup fails if the provider can't initialise.
- Tested here on SQLite (same code path); a PostgreSQL server was not available on the build machine.
