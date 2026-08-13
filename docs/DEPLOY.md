# Deploying

Two pieces, deployed separately, because they are different shapes:

- **Next.js frontend → Vercel.** It is a Node app with server-rendered routes and
  a BFF layer; that is what Vercel is for.
- **Django API → a container host** (Railway, Render, Fly.io, or your own).
  Vercel's serverless runtime is a poor fit for Django: long-lived database
  connections, an ORM that expects a warm process, and file uploads all fight it.
  Do not try to force it.
- **PostgreSQL → Supabase** (or any managed Postgres). Supabase is used purely as
  hosted Postgres here — Django owns auth, permissions and migrations, so
  Supabase Auth and RLS are not in play.

> **Before real users:** the data-localisation requirement in
> [COMPLIANCE.md](COMPLIANCE.md) means Postgres and object storage belong on
> Ethiopian-hosted infrastructure. A Supabase region in Frankfurt is fine for a
> demo and is a disclosed gap, not a solution.

---

## 1. Database (Supabase)

Create a project, then take the **connection string** from
*Project Settings → Database → Connection string → URI*. Supabase shows the
password only at project creation; if you no longer have it, use *Reset database
password* on the same page.

Use the **session pooler** (port `5432`) for Django. The transaction pooler
(`6543`) does not support prepared statements or `SET` in the way the ORM
expects.

```bash
export POSTGRES_HOST=aws-0-eu-central-1.pooler.supabase.com
export POSTGRES_PORT=5432
export POSTGRES_DB=postgres
export POSTGRES_USER=postgres.<project-ref>
export POSTGRES_PASSWORD=<the database password>

cd backend
python manage.py migrate
python manage.py seed          # demo data; skip for a real deployment
```

`migrate` creates every table, index, constraint and the two append-only
triggers. Nothing else is needed — do not hand-load a SQL dump.

---

## 2. API (container host)

`backend/Dockerfile` builds a gunicorn image with a health check on
`/api/v1/health/`.

Required environment:

```bash
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=<64+ random characters>
DJANGO_ALLOWED_HOSTS=api.your-domain.et
POSTGRES_HOST=...            # as above
POSTGRES_PORT=5432
POSTGRES_DB=postgres
POSTGRES_USER=postgres.<project-ref>
POSTGRES_PASSWORD=...
REDIS_URL=redis://...        # required if you run more than one worker
FRONTEND_BASE_URL=https://your-domain.et
CORS_ALLOWED_ORIGINS=https://your-domain.et
CSRF_TRUSTED_ORIGINS=https://your-domain.et

# Read this one carefully — see §4.
TRUSTED_PROXY_HOPS=1
CONSOLE_ALLOWLIST_FAIL_OPEN=false

# Chapa — leave empty to stay in sandbox mode.
CHAPA_SECRET_KEY=...
CHAPA_PUBLIC_KEY=...
CHAPA_WEBHOOK_SECRET=...
CHAPA_CALLBACK_URL=https://api.your-domain.et/api/v1/payments/chapa/webhook/
CHAPA_RETURN_URL=https://your-domain.et/campaigns/thank-you
```

`config/settings/prod.py` refuses to start with the development secret key.

### First superadmin

```bash
python manage.py createsuperuser      # creates a superadmin role account
```

Then add your office range to the console allowlist **before** setting
`CONSOLE_ALLOWLIST_FAIL_OPEN=false`, or you will lock yourself out:

```bash
python manage.py shell -c "
from apps.security.models import ConsoleIPRule
ConsoleIPRule.objects.create(label='Addis office', cidr='196.188.x.y/32')
"
```

---

## 3. Frontend (Vercel)

```bash
cd frontend
npx vercel --prod
```

Environment variables in the Vercel project:

| Variable | Value |
|---|---|
| `API_BASE_URL` | `https://api.your-domain.et/api/v1` |
| `NEXT_PUBLIC_SITE_NAME` | `Jebena Link` |

`API_BASE_URL` is server-side only and is never exposed to the browser — the BFF
in `app/api/proxy/[...path]/route.ts` is the only thing that talks to Django.

To deploy from CI instead, set `VERCEL_TOKEN` and run
`npx vercel --prod --token "$VERCEL_TOKEN" --yes`.

---

## 4. `TRUSTED_PROXY_HOPS` — get this right

The console IP allowlist is only as trustworthy as the client IP it is given.
Django reads `X-Forwarded-For` counting `TRUSTED_PROXY_HOPS` entries **from the
right**, because each proxy appends and the leftmost values are whatever the
client sent.

| Topology | Value |
|---|---|
| Django exposed directly | `0` |
| One nginx / ALB / Railway edge | `1` |
| Cloudflare in front of an ALB | `2` |

Setting it too high reads an address your infrastructure did not write. Setting
it to `0` behind a proxy makes every request look like it came from the proxy,
so the allowlist matches everyone or no one. Verify after deploying:

```bash
curl -s https://api.your-domain.et/api/v1/auth/session/ \
  -H "Authorization: Bearer $TOKEN" | jq .client_ip
```

That must be *your* address, and must not change when you add a fake
`X-Forwarded-For` header to the request.

---

## 5. Chapa webhook

Register `https://api.your-domain.et/api/v1/payments/chapa/webhook/` in the Chapa
dashboard and set the signing secret as `CHAPA_WEBHOOK_SECRET`.

The endpoint verifies the HMAC-SHA256 signature over the raw body before
trusting anything, stores every delivery verbatim in `payments_webhook_event`,
and treats the callback only as a *hint* — the amount and final status written to
the ledger come from Chapa's verify endpoint, so a forged callback settles
nothing. Duplicate deliveries are absorbed by a unique constraint rather than a
check-then-act, so an at-least-once provider cannot credit a campaign twice.

With no `CHAPA_SECRET_KEY` set, the client runs in sandbox mode and the whole
flow — initialise, redirect, return, settle, ledger, payout — works offline with
deterministic fake references. It never fabricates a settlement when a real key
is present.

---

## 6. Post-deploy checklist

```bash
curl -s https://api.your-domain.et/api/v1/health/          # {"status":"ok"}
curl -s https://api.your-domain.et/api/v1/meta/ | jq .tracks
python scripts/run_rules.py --rescore-all
```

- [ ] `/api/v1/health/` returns `ok`
- [ ] Console IP allowlist has at least one range covering your operators
- [ ] `CONSOLE_ALLOWLIST_FAIL_OPEN=false`
- [ ] `TRUSTED_PROXY_HOPS` verified against a real request
- [ ] Sign-in from an unlisted network is refused for an admin account
- [ ] `REDIS_URL` set if running more than one worker (rate limits are per-process otherwise)
- [ ] Chapa webhook registered and a test contribution settles end to end
- [ ] `CROWDFUNDING_ENABLED` matches your licensing position
