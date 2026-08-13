<div align="center">

<img src="brand/jebena-mark.svg" alt="" width="96">

# Jebena Link

**Structured disclosure and introductions between Ethiopian startup founders and investors.**

</div>

---

Capital in Addis Ababa does not fail to exist. It fails to *find* the right
company — and when it does, it prices the uncertainty punitively.

Primary research with five Ethiopian founders and investors produced three
findings this product is built to answer:

| | Finding |
|---|---|
| **P1** | Founders and investors find each other almost entirely through personal recommendation. Companies outside an existing network are structurally invisible. |
| **P2** | Investors receive incomplete, unstandardised information, price the gap as risk, and demand disproportionately large equity to cover it. **The equity premium is largely an information premium.** |
| **P3** | One investor interviewed said he would be strongly interested in investing through a platform *if* the information were structured and trustworthy. |

Jebena Link attacks P2, because it is the root cause and the tractable one. Every
company answers **the same questions**. What has been checked is marked, by whom,
and when. What is missing is shown as missing.

---

## The two tracks, and why they are separate

This is the most important thing to understand about the codebase.

### Track A — investor introductions. No money, ever.

An investor discovers a company through standardised disclosure and asks for an
introduction. Contact details unlock for both sides only when the founder
accepts. The platform never holds, routes, escrows, pools or transfers investor
capital, and never allocates equity. Every conversation and every transaction
happens off-platform between the two parties.

Holding investor capital or intermediating securities sits inside the Ethiopian
Capital Market Authority perimeter (Capital Market Proclamation No. 1248/2021;
Directive No. 1009/2024 names *Crowdfunding Intermediary* as a licensed
category). Introductions are lawful. Custody and allocation are not, without
licences this project does not have.

### Track B — community crowdfunding. Money **is** held.

Members of the public contribute in ETB through **Chapa** to a published
campaign. Contributions are collected into a platform-controlled account, held
against that campaign, and disbursed to the beneficiary company after an
explicit administrator approval.

This track is **reward and donation based**. A contribution buys no shares, no
ownership, no dividend, no profit share and no repayment right. That is not a
setting — it is enforced in four places:

1. `Contribution.terms_ack` carries a `CHECK` constraint. A contribution row that
   has not been acknowledged as *not an investment* cannot be written at all.
2. `FundingModel` is a one-value enum, so adding equity is a visible schema
   change that has to pass review.
3. The `campaign.reward_model_only` rule blocks anything else, always.
4. There is no equity, ownership, dividend or repayment column anywhere.

Track B holds third-party funds and therefore needs, at minimum, an NBE
payment-services relationship through the licensed PSP, and possibly an ECMA
crowdfunding-intermediary licence. **This build carries the boundary in code and
documents the outstanding licences** — see [`docs/COMPLIANCE.md`](docs/COMPLIANCE.md).

> **On "funding the startup that needs it most":** the need index decides which
> campaigns are shown **first**. It never decides where anyone's money goes. A
> contribution is earmarked to the campaign the contributor chose and can only be
> disbursed to that campaign's company, or refunded. The ledger has no operation
> that could express moving it anywhere else.

---

## Stack

| Layer | Choice |
|---|---|
| Database & API | **Django 5.1 + Django REST Framework**, PostgreSQL 16/17 |
| Frontend | **React 19 + Next.js 15** (App Router), hand-written CSS design system |
| Auth | JWT (SimpleJWT), stored in httpOnly cookies, never readable from JS |
| Payments | **Chapa** — Track B only, with an offline sandbox mode |
| Rules | A declarative rule engine with no Django imports, runnable from the CLI |

The browser never talks to Django directly. Next.js route handlers act as a BFF,
attaching the access token server-side from an httpOnly cookie.

---

## Quick start

```bash
# 1. Postgres
createdb jebena   # or: docker compose up -d db

# 2. Backend
cd backend
pip install -r requirements.txt
cp ../.env.example ../.env        # then edit
python manage.py migrate
python manage.py seed             # builds the demo world
python manage.py runserver

# 3. Frontend
cd ../frontend
npm install
npm run dev                       # http://localhost:3000
```

Seeded accounts all share the password `JebenaDemo2026!`:

| Email | Role |
|---|---|
| `superadmin@jebena.link` | Superadmin |
| `admin@jebena.link` | Admin |
| `moderator@jebena.link` | Moderator |
| `thewodros.investor@nisir.example.et` | Investor (accredited) |
| `hiwot@diasporafund.example` | Investor (diaspora) |
| `thewodros@nisir.example.et` | Startup |
| `bamlak@medhanit.example.et` | Startup |

Console roles are additionally gated by the IP allowlist. The seed allows
loopback and the RFC1918 ranges, and adds an inactive `0.0.0.0/0` escape hatch a
superadmin can enable for a public demo.

---

## The rulebook

The MVP's decision logic lives in [`backend/apps/scoring/rules.py`](backend/apps/scoring/rules.py)
as **data, not branches** — 47 rules across 6 rulesets, each one carrying its own
explanation and remedy in English and Amharic.

```bash
python scripts/run_rules.py --list                    # print the whole rulebook
python scripts/run_rules.py --startup medhanit        # score a real company
python scripts/run_rules.py --startup shega-pay --ruleset publication
python scripts/run_rules.py --campaign nisir-second-line
python scripts/run_rules.py --ruleset campaign --facts hypothetical.json
python scripts/run_rules.py --rescore-all
```

It exits `1` when a blocking rule fails, so it works in CI. It also runs with no
database at all — feed it a JSON file of facts and it gives the same verdict the
API would.

| Ruleset | What it decides |
|---|---|
| `readiness` | 0–100. What is known about a company, weighted by what has been checked. |
| `publication` | May this profile go live? |
| `introduction` | May this investor request an introduction? |
| `campaign` | May this company hold the public's money? *(strictest set in the file)* |
| `need` | 0–100. How acute is this campaign's need? **Ranking only.** |
| `risk` | Flags a reviewer should read before deciding anything. |

The whole rulebook is also published at `/rules` in the app, unauthenticated. A
founder should be able to read exactly what will be checked before they start.

---

## RBAC

Five roles, one capability matrix in
[`backend/apps/accounts/roles.py`](backend/apps/accounts/roles.py). Nothing
re-implements a permission check with an inline role comparison.

| Role | Holds |
|---|---|
| **superadmin** | Everything. The only role that can create console accounts, assign roles, and change the console IP allowlist. |
| **admin** | Users, verifications, campaign approval, and the money controls (disbursement approve/execute, refunds). |
| **moderator** | Review and verification. **No money capability at all** — can suspend a campaign, can never approve or execute a payout. |
| **investor** | Discovery, signal, watchlist, introductions. Never has capital held by the platform. |
| **startup** | Its own tenant: profile, disclosure, documents, campaign; responds to introductions. |

Separations enforced by tests in [`backend/tests/test_rbac.py`](backend/tests/test_rbac.py):
a moderator's capability set never intersects the money capabilities; only a
superadmin edits the allowlist; introductions flow one way.

---

## Multitenancy

A **Tenant** is an organisation — in practice almost always a startup. Shared
database, shared schema, mandatory `tenant` foreign key on every tenant-owned
table, and querysets that refuse to run unscoped
(`TenantScopedQuerySet.for_user()`). Console roles do **not** get a free widening
in that helper; a view that legitimately needs every row calls `.all()`
explicitly, so the widening is visible at the call site.

---

## IP access control

Three distinct mechanisms, deliberately not merged into one table:

- **Console allowlist** (`ConsoleIPRule`) — superadmin/admin/moderator can only
  reach the operator console from allowlisted ranges, and a console account
  cannot even *mint a token* from outside them. Superadmin-managed only.
- **Per-tenant allowlist** (`TenantIPRule`) — a company restricting where its own
  team may sign in. Opt-in, and the API refuses to switch enforcement on from an
  address the new rules would lock you out of.
- **Denylist** (`IPBlock`) — mostly written automatically after repeated failed
  logins. The block lands on the **address, not the account**: locking the
  account would hand an attacker a denial of service against any user they can
  name.

Client IP is read from `X-Forwarded-For` counting `TRUSTED_PROXY_HOPS` **from the
right**. Counting from the left — the common mistake — lets anyone set their own
IP with a header and walk straight through the allowlist. There is a test for it.

Every sensitive action is recorded in an append-only `AuditLog` with IP, country
and user-agent: profile views, document access, contact unlocks, verification
decisions, consent changes, and every money event.

---

## What is append-only, and how

| Table | Guard |
|---|---|
| `security_audit_log` | Model `save()`/`delete()` raise **and** a Postgres trigger blocks UPDATE/DELETE |
| `campaigns_ledger_entry` | Same — model guard plus trigger |
| `intros_request_event` | Model guard |

The model layer only protects code that goes through the ORM. The triggers make
it true for anything that can reach the database — a shell, a psql session, a
future service in another language. Money history that can be edited is not a
ledger, it is a spreadsheet.

---

## Design

The palette is the argument, and it is five values:

| Token | Hex | Use |
|---|---|---|
| `--brand-ink` | `#1A1512` | Text, the jebena silhouette |
| `--brand-paper` | `#F1F3ED` | Page. Cool, pale, greenish — *unroasted bean*, not cream |
| `--brand-raw` | `#7F9068` | The one accent: verification, active state, the pour |
| `--brand-cherry` | `#A32B22` | **Reserved.** Only missing or unverified disclosure. Never decorative |
| `--brand-steam` | `#726D66` | Metadata, labels, secondary text |

`--cherry` appears only where information is absent, so a profile with gaps is
visibly, uncomfortably red-flecked and a complete one is calm.

Everything sits on **liquid glass**: translucent panes with a blurred, saturated
backdrop and a specular hairline along the top edge, over a fixed ambient wash.
Full light and dark themes, plus a `system` setting that follows the device.

Type is three roles: `Noto Serif Ethiopic` for display (both Amharic *and* Latin,
deliberately), `Archivo` for body, `IBM Plex Mono` for every figure — tabular, so
numbers line up in a column, because comparing them is the investor's whole job.

**The pour** is the one place the product spends its boldness: on first load the
jebena tilts and beans fall. Once per session, under 1.2 seconds, skipped
entirely under `prefers-reduced-motion`. Nothing else animates beyond hover and
focus.

---

## Bilingual

Every user-facing string goes through a lookup keyed for `en` and `am`
([`frontend/lib/i18n.ts`](frontend/lib/i18n.ts)) — nothing is hardcoded in a
component. Content is bilingual by **column pair** (`name_en` / `name_am`), never
one column with a language flag. Amharic search is backed by GIN trigram indexes;
plain `ILIKE` over Ethiopic text crawls without them.

---

## Tests

```bash
cd backend && python manage.py test tests
```

78 tests. The ones that matter are the negative cases: a moderator holding no
money capability, a spoofed `X-Forwarded-For` failing to reach the console, a
self-approved payout rejected by the database, a duplicate webhook not crediting
a campaign twice, and an equity funding model blocked under every configuration.

---

## Repository

```
backend/            Django + DRF
  apps/accounts/      identity, 5-role capability matrix, consent
  apps/tenancy/       organisations, membership, tenant scoping
  apps/security/      IP allowlists, blocks, rate limits, audit log
  apps/startups/      companies, team, documents, discovery
  apps/disclosure/    the standardised questionnaire, as data
  apps/investors/     investor profiles, thesis, watchlist
  apps/intros/        introductions and the contact unlock
  apps/signals/       community signal — non-allocative by construction
  apps/moderation/    verification and the review queue
  apps/campaigns/     Track B: campaigns, ledger, disbursements
  apps/payments/      Chapa client, webhooks, the money state machine
  apps/scoring/       the rule engine and the rulebook
  scripts/run_rules.py
frontend/           React 19 + Next.js 15
brand/              logo, favicon, app icons
docs/               COMPLIANCE.md, RBAC.md
```

---

## Known gaps, stated openly

- **Data localisation.** Proclamation No. 1321/2024 requires personal data
  collected in Ethiopia to be stored on servers in Ethiopia. This build runs on
  foreign-hosted infrastructure. Production moves to Ethiopian-hosted Postgres
  and object storage.
- **Licensing.** Track B needs the licences described above. The stated path is
  the ECMA regulatory sandbox first.
- **KYC/AML.** Designed for, not implemented at production grade. Fayda eKYC is
  on the roadmap.

Judges and regulators respect a disclosed gap far more than an undisclosed one.

---

<div align="center">
<sub>

**Jebena Link does not hold, transfer, or invest investor money.
Introductions happen here; investment happens between you and the investor.**

</sub>
</div>
