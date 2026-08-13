#!/usr/bin/env bash
#
# Jebena Link — one-shot deploy.
#
# Run this from your own machine. It loads the Supabase database and deploys the
# frontend to Vercel.
#
#   chmod +x scripts/deploy.sh
#   ./scripts/deploy.sh
#
# It prompts for anything it needs and never writes a secret to disk.

set -euo pipefail

BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[32m'; RED=$'\033[31m'; OFF=$'\033[0m'
step() { printf '\n%s==> %s%s\n' "$BOLD" "$1" "$OFF"; }
ok()   { printf '%s  ✓ %s%s\n' "$GREEN" "$1" "$OFF"; }
die()  { printf '%s  ✗ %s%s\n' "$RED" "$1" "$OFF" >&2; exit 1; }

cd "$(dirname "$0")/.."
ROOT=$(pwd)

# ---------------------------------------------------------------------------
step "1/3  Supabase database"
# ---------------------------------------------------------------------------
# Copy the URI from:
#   Supabase dashboard -> Project Settings -> Database -> Connection string -> URI
# Use the SESSION pooler (port 5432). The transaction pooler on 6543 does not
# support the prepared statements Django's ORM relies on.
if [ -z "${DATABASE_URL:-}" ]; then
  printf '  Paste your Supabase connection URI (session pooler, port 5432)\n'
  printf '  %sPassword may contain special characters — paste it exactly as shown.%s\n' "$DIM" "$OFF"
  printf '  URI: '
  read -r DATABASE_URL
fi
[ -n "$DATABASE_URL" ] || die "No connection URI given."

# Split the URI into the discrete settings Django expects. Doing it here rather
# than passing a DSN avoids having to URL-encode a password containing !, @ or %.
python3 - "$DATABASE_URL" <<'PY' > /tmp/jebena-db.env
import sys, urllib.parse as u
p = u.urlparse(sys.argv[1])
if not p.hostname:
    raise SystemExit("Could not parse that URI. It should start with postgresql://")
print(f"export POSTGRES_HOST={p.hostname}")
print(f"export POSTGRES_PORT={p.port or 5432}")
print(f"export POSTGRES_DB={(p.path or '/postgres').lstrip('/') or 'postgres'}")
print(f"export POSTGRES_USER={u.unquote(p.username or 'postgres')}")
print(f"export POSTGRES_PASSWORD={u.unquote(p.password or '')!r}")
PY
# shellcheck disable=SC1091
. /tmp/jebena-db.env
rm -f /tmp/jebena-db.env
ok "Parsed connection for $POSTGRES_HOST:$POSTGRES_PORT"

cd "$ROOT/backend"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
export DJANGO_SETTINGS_MODULE=config.settings.dev
export DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')}"

# `migrate` is what creates the schema — do not hand-load a SQL dump instead, or
# django_migrations ends up empty and the next migrate tries to rebuild
# everything on top of existing tables.
python manage.py migrate --noinput
ok "Schema applied"

python manage.py seed
ok "Seed data loaded"
cd "$ROOT"

# ---------------------------------------------------------------------------
step "2/3  Deploy the frontend to Vercel"
# ---------------------------------------------------------------------------
command -v vercel >/dev/null 2>&1 || npm i -g vercel@latest

cd "$ROOT/frontend"
if [ -z "${API_BASE_URL:-}" ]; then
  printf '  Where is the Django API? (blank for now — data pages stay empty until it is hosted)\n'
  printf '  API base URL [https://api.example.et/api/v1]: '
  read -r API_BASE_URL
fi

DEPLOY_ARGS=(--prod --yes)
[ -n "${VERCEL_TOKEN:-}" ] && DEPLOY_ARGS+=(--token "$VERCEL_TOKEN")
[ -n "$API_BASE_URL" ] && DEPLOY_ARGS+=(--build-env "API_BASE_URL=$API_BASE_URL" --env "API_BASE_URL=$API_BASE_URL")

URL=$(vercel "${DEPLOY_ARGS[@]}" | tail -1)
ok "Frontend live at $URL"
cd "$ROOT"

# ---------------------------------------------------------------------------
step "3/3  What is left"
# ---------------------------------------------------------------------------
cat <<EOF

  The Django API still needs a host — Vercel's serverless runtime is a poor fit
  for it (long-lived DB connections, a warm ORM, file uploads). Any container
  host works, and backend/Dockerfile is ready:

    Railway   railway up          (from backend/)
    Render    new Web Service, Docker, root backend/
    Fly.io    fly launch          (from backend/)

  Give it the same POSTGRES_* values used above, plus:

    DJANGO_SETTINGS_MODULE=config.settings.prod
    DJANGO_SECRET_KEY=<64+ random chars>
    DJANGO_ALLOWED_HOSTS=<api hostname>
    FRONTEND_BASE_URL=$URL
    CORS_ALLOWED_ORIGINS=$URL
    CSRF_TRUSTED_ORIGINS=$URL
    TRUSTED_PROXY_HOPS=1          # see docs/DEPLOY.md §4 before changing
    CONSOLE_ALLOWLIST_FAIL_OPEN=false

  Then re-run this script with API_BASE_URL set to the API's /api/v1 and the
  whole app is live.

EOF
ok "Done"
