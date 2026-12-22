#!/usr/bin/env bash
# Local stack: Firebase emulators (auth, firestore, storage) + admin API + Angular dev server.
#   Console:  http://localhost:4300/admin/      API docs: http://localhost:8090/admin/api/v1/docs
#   Emulator UI: http://localhost:4001
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export FIREBASE_PROJECT_ID="${FIREBASE_PROJECT_ID:-demo-admin}"
export FIRESTORE_EMULATOR_HOST=127.0.0.1:8086
export FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
export FIREBASE_STORAGE_EMULATOR_HOST=127.0.0.1:9199
export STORAGE_EMULATOR_HOST=http://127.0.0.1:9199
export ADMIN_SETUP_CODE="${ADMIN_SETUP_CODE:-local-setup-code-1234}"
export ALLOWED_ORIGINS='["http://localhost:4300","http://127.0.0.1:4300"]'

cd "$ROOT"
firebase emulators:start --only auth,firestore,storage --project "$FIREBASE_PROJECT_ID" &
EMU=$!
trap 'kill $EMU $API $WEB 2>/dev/null || true' EXIT
until curl -s 127.0.0.1:8086 >/dev/null 2>&1 && curl -s 127.0.0.1:9099 >/dev/null 2>&1; do sleep 1; done

(cd ../backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8090 --reload) &
API=$!
(cd frontend && npx ng serve --port 4300 --host 127.0.0.1) &
WEB=$!
wait
