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

## Authorisation

Full detail in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). The shape:

**One account, many contexts.** A person has one account for life and *acts as*
several things — themselves, each organisation they belong to, the platform
administration. A `role` column on the user breaks the first time somebody is
both a founder and an angel investor, which in Addis is the common case.

**Permissions in code, roles in data.** `backend/apps/authorisation/catalog.py`
fixes the ~70 capabilities that can exist; administrators build roles from it
through the UI. An attacker with database access cannot mint a capability the
code never anticipated, and a customer's org chart is still editable at 2am.

**A grant is five things**: account × role × scope × window × context-kind.
Scope is a *ceiling* — each permission resolves to the widest scope it declares
that stays under it, and one that declares nothing under it is dropped rather
than widened to fit.

Five invariants enforced when the grant is *created*, not when it is used:
no self-escalation · protected permissions need a superadmin · dual control ·
separation of duties · high-risk grants expire.

Nothing branches on a role *name*. `if role.name == "Admin"` is how a customer
renaming a role becomes a privilege escalation; a test asserts renaming changes
nothing.

The administration is itself a tenant with seven teams (moderation, customer
service, compliance, identity, payments, risk, audit), so access reviews and
authorisation tests work on administrators with no second implementation. The
Superadmin role deliberately excludes `admin.audit.view` — the account that
creates administrators is not the account that audits them.

---

## Multitenancy

**Two planes.** The control plane (`public` schema) holds identity, the
organisation registry, authorisation, verification and the marketplace — the
things that are meant to be queried across organisations. Each organisation
also gets **its own Postgres schema** holding its private workspace: drafts,
internal notes, working documents, deal-room material.

Private-plane tables carry no `organisation` foreign key. The schema *is* the
scope, so a forgotten `.filter(organisation=…)` — the most common multi-tenant
leak there is — cannot reach them.

```python
with schema_context(org):
    WorkspaceNote.objects.filter(...)   # that org's schema only

WorkspaceNote.objects.all()             # RuntimeError, never a silent fallback
```

`django-tenants` was not adopted wholesale: it routes on the `Host` header, and
a tenant boundary must not depend on an input the client chooses. The active
organisation comes from a server-side context selection, re-validated against
live membership on every request — so removing someone takes effect on their
next call, not at token expiry.

The older shared-schema `Tenant` model still backs the feature apps and is
being migrated behind `Organisation`.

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
| `audit_event` | Model guard, trigger, **and** a per-row hash chain — `verify_chain()` locates any break |
| `identity_consent_grant` | Model guard plus trigger; withdrawal appends a row rather than flipping one |
| `identity_security_event` | Model guard plus trigger |
| `verify_claim_decision` | Model guard plus trigger |
| `admin_case_event` | Model guard plus trigger |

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

127 tests. The ones that matter are the negative cases — 44 of them do nothing
but assert a refusal:

- a founder asking to act for another organisation resolves to no access at all
- a workspace row that does not exist outside its own schema
- `search_path` restored even when the block raises
- nobody granting a permission they do not hold themselves
- an organisation role refusing to contain `admin.*` anything
- request-refund and approve-refund refusing to land on one account
- break-glass refusing self-approval by either the requester or the subject
- an audit entry surviving `.update()` because the trigger refuses it
- a forged audit row located precisely by the hash chain
- a trade licence that stops gating the moment it expires, not overnight
- an equity funding model blocked by the flag, by `clean()`, **and** by a CHECK
  constraint

`TestPositivePathsStillWork` is the tripwire: most refusal tests would keep
passing if the code they exercise were deleted, so a handful of positives
confirm the machinery is still there.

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
docs/               ARCHITECTURE.md, COMPLIANCE.md, RBAC.md, DEPLOY.md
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
  on the roadmap; the claim types are already modelled.
- **Two authorisation systems in the tree.** The new control plane
  (`apps/identity`, `apps/organisations`, `apps/authorisation`) is complete and
  tested, but the feature apps still resolve permissions through the older
  static five-role matrix in `apps/accounts/roles.py`. Both work; migrating the
  view layer across is the next piece of work, and until it lands
  `apps/accounts/roles.py` remains the live path for the existing endpoints.

Judges and regulators respect a disclosed gap far more than an undisclosed one.

---

<div align="center">
<sub>

**Jebena Link does not hold, transfer, or invest investor money.
Introductions happen here; investment happens between you and the investor.**

</sub>
</div>
