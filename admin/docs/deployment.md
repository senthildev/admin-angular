# Deployment

Replace `YOUR_PROJECT`, `YOUR_SITE` and `REGION` below with your own values. The Cloud Run region in
`firebase.json` (`hosting.rewrites[].run.region`) must match the region you deploy the API to.

| Piece | Source | Target |
|---|---|---|
| Console | `admin/frontend` (production build, copied to `frontend/dist-hosting/admin` by the Hosting predeploy) | Hosting target `admin-panel` (site `YOUR_SITE`), `/admin/**` → `/admin/index.html`, `/` → `/admin/` |
| API | `backend/` (admin routes under `/admin/api/v1`) | Cloud Run `admin-panel-api` (`REGION`), reached through the Hosting rewrite `/admin/api/**` |
| Encryption key | Secret Manager `admin-panel-secrets-key` | mounted as `SECRETS_ENCRYPTION_KEY` |
| Runtime identity | service account `admin-panel-api@YOUR_PROJECT.iam.gserviceaccount.com` | Firestore user, Firebase Auth admin, objectAdmin on the default bucket, token creator on itself |
| Storage | bucket `YOUR_PROJECT.firebasestorage.app` | rules `infrastructure/storage/storage.rules` (deny all; uploads go through the API) |
| Indexes | `admin/infrastructure/firestore/indexes.json` | Firestore `(default)` database |

The admin API answers only requests that arrive through `ADMIN_HOSTS` (set it to `YOUR_SITE.web.app`
in `backend/deploy/production.env.yaml`), so the raw Cloud Run URL returns 404.

## Setup (once)

```bash
cd admin
firebase use --add YOUR_PROJECT                       # alias it "production"
firebase target:apply hosting admin-panel YOUR_SITE --project production
python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())" | \
  gcloud secrets create admin-panel-secrets-key --data-file=- --project YOUR_PROJECT
```

Edit `backend/deploy/production.env.yaml` (project ID, origins, `ADMIN_HOSTS`).

## Deploy

Run from the repo root with credentials that can administer the project.

```bash
# API
cd backend
gcloud run deploy admin-panel-api --source . --region REGION --project YOUR_PROJECT \
  --service-account admin-panel-api@YOUR_PROJECT.iam.gserviceaccount.com \
  --env-vars-file deploy/production.env.yaml \
  --set-secrets SECRETS_ENCRYPTION_KEY=admin-panel-secrets-key:latest \
  --allow-unauthenticated --min-instances 0 --max-instances 3 --memory 512Mi --timeout 60

# Console (the predeploy step builds it)
cd ../admin
firebase deploy --only hosting:admin-panel --project production
```

Then open `https://YOUR_SITE.web.app/admin/` and complete the setup wizard.

Don't deploy `firestore` rules from here: the `(default)` database is server-only and its rules
are managed with the product. Never rotate the encryption key in place: stored provider secrets
would become unreadable.

## Other products

Copy `admin/frontend` and the backend's admin modules into the product, add the `/admin/**`
rewrites and header block to its `firebase.json`, deploy the backend to Cloud Run and point
`/admin/api/**` at it. Nothing in the console is product-specific; collections are created on first use.

## Gotchas found while testing

- Plain `<form (ngSubmit)>` without `[formGroup]` reloads the page under ReactiveForms; use `(submit)`.
- Hosting → Cloud Run requests time out after 60 s: long exports and backups should run as tasks.
