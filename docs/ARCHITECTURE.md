# Jebena Link — multi-tenancy and authorisation

This document describes what was built and, where it matters, why the obvious
alternative was rejected. It is the reference for anyone touching
`apps/identity`, `apps/organisations`, `apps/authorisation`,
`apps/verification`, `apps/administration` or `apps/audit`.

---

## 1. One account, many contexts

A person has exactly one account for their whole life on the platform. They do
not get a founder account and an investor account. The account can *act as*
several things:

```
account ──┬── personal context          acting as themselves
          ├── organisation context      acting for Abol Coffee PLC
          ├── organisation context      acting for a fund they advise
          └── administration context    acting as a moderator
```

**Why not a `role` column on the user?** Because the first person who is both a
founder and an angel investor breaks it — and in Addis that is the common case,
not the edge case. It also makes "acting in the wrong capacity" undetectable:
with no selected context there is nothing to be wrong about, so an audit entry
can only say *who*, never *as what*.

The active context is chosen server-side. The session or JWT carries an opaque
`ContextSelection` id; `apps/authorisation/middleware.py` looks it up, confirms
it belongs to the calling account, and re-checks the membership behind it on
**every request**. Removing somebody from an organisation therefore takes effect
on their next call, not when their token expires.

### What is trusted

| Source | Trusted? |
|---|---|
| Authenticated account id, from a signature we made | yes |
| Rows in the database | yes |
| Organisation id in the URL, body or query string | **no** |
| Role or permission name sent by the client | **no** |
| `X-Jebena-Context` header | only as a selection id, then ownership-checked |

Views may still take an organisation in the URL for routing. The authorisation
answer comes from `request.actor`, never from the request.

---

## 2. Two planes

```
┌─ public schema ────────────────────────────────────────────────┐
│  identity · organisations · authorisation · verification       │
│  administration · audit · marketplace                          │
│                                                                 │
│  Queried ACROSS organisations. Holds what an organisation has   │
│  agreed to expose, plus what the platform needs to govern it.   │
└─────────────────────────────────────────────────────────────────┘
┌─ org_abol_coffee ──┐ ┌─ org_nisir_plc ────┐ ┌─ org_… ──────────┐
│  ws_note           │ │  ws_note           │ │                  │
│  ws_document       │ │  ws_document       │ │                  │
│  ws_profile_draft  │ │  ws_profile_draft  │ │   one schema     │
│  ws_data_room_entry│ │  ws_data_room_entry│ │   per tenant     │
│  ws_activity       │ │  ws_activity       │ │                  │
└────────────────────┘ └────────────────────┘ └──────────────────┘
```

Private-plane tables carry **no `organisation` foreign key**. The schema *is*
the scope. A forgotten `.filter(organisation=…)` — the single most common
multi-tenant leak — cannot happen to a table that only ever contains one
tenant's rows.

`Organisation.schema_name` is the only pointer from the control plane into a
private schema, and it is immutable after creation: changing it would orphan a
customer's data with no way back.

### Why not `django-tenants` wholesale

`django-tenants` routes on the request's hostname and replaces `migrate` with
`migrate_schemas` project-wide. Two problems:

1. A hostname is client-supplied. Routing the tenant boundary on a `Host` header
   makes the boundary depend on an input the attacker chooses.
2. Only workspace models belong in private schemas. Identity, the registry,
   authorisation and the marketplace are deliberately cross-organisation, and a
   project-wide router would have to be fought at every one of those call sites.

So `apps/organisations/schemas.py` owns a narrow, explicit version: schema
creation, schema entry, and a guarantee that a workspace query cannot run
without a schema selected.

```python
with schema_context(org):
    WorkspaceNote.objects.filter(...)      # reads org's schema only

WorkspaceNote.objects.all()                # RuntimeError — no silent fallback
```

`search_path` is connection state and connections are pooled, so every entry
point restores the previous value in a `finally`, and a failure to restore
closes the connection rather than returning it to the pool pointing at a
tenant.

### Deploying a workspace model

Workspace models are `managed = False`; their DDL is emitted per schema.
After any deploy that adds one:

```bash
python manage.py sync_workspaces
```

Without it, organisations created before the deploy lack the new table while
those created after it have it, and the bug reports look random.

---

## 3. Authorisation

```
    catalog.py  ─────  code decides what CAN exist
        ↓
    Role        ─────  administrators decide who GETS it (rows, edited in UI)
        ↓
    RoleAssignment ──  account × role × scope × window × context-kind
        ↓
    ActorContext ────  the single answer to "may they"
```

**Permissions live in code** (`apps/authorisation/catalog.py`, ~70 of them).
An attacker with database access cannot mint a capability the code never
anticipated. **Roles live in data**, so a customer's org chart is editable at
2am without a release.

A grant is never "this account has this permission". It is always five things
at once, and dropping any of them loses a real guarantee:

| Component | What is lost without it |
|---|---|
| scope | a moderator who should see one queue sees all of them |
| window | a contractor's access outlives the contract |
| context-kind | admin permissions leak into the same person's founder session |
| role | no way to change many people's access at once |
| account | — |

### Scope is a ceiling, not an exact match

A role is a bundle, and its permissions do not all support the same scopes. A
Founder role holds `organisation.edit` (organisation-scoped) alongside
`personal.startup.create` (self-scoped). Requiring one scope to fit all of them
would make the role ungrantable; applying the assignment's scope regardless
would grant the personal permission at organisation width.

So the assignment's scope **caps** the grant. Each permission resolves to the
widest scope *it* declares that stays under the cap. A permission with nothing
at or below the cap is **dropped**, never widened to fit
(`catalog.effective_scope`).

### Five invariants, enforced at grant time

Enforced when someone tries to *create* the violation — while a human is present
to be told why — rather than when it is later used.

1. **No self-escalation.** You may only grant permissions you hold. Without
   this, "can create roles" silently means "can do anything".
2. **Protected permissions need a superadmin.** Granting administration roles,
   managing the catalogue, impersonation and retention are not delegable.
3. **Dual control.** A `dual_control` permission needs a second, different
   account to approve.
4. **Separation of duties.** `SeparationRule` pairs cannot be held together —
   six are seeded, including request-refund ⊥ approve-refund and
   grant-roles ⊥ read-audit.
5. **High risk expires.** A grant containing a high or critical permission must
   carry an end date (default 90 days, hard maximum 90).

### Never branch on a role name

`if role.name == "Admin"` is how a customer renaming a role becomes a privilege
escalation. Names are customer-chosen labels. A test asserts renaming a role
changes nothing.

### Break-glass

Denying emergency access entirely does not prevent it — it moves it to a shared
superadmin login or a direct database session, neither of which leaves a usable
trail. So the emergency path *is* the audited path:

- expires on a clock, not on someone remembering (default 60 min, max 480);
- cannot be self-approved — the approver must differ from **both** the requester
  and the subject;
- activation writes a `critical` audit entry;
- everything done under it is tagged with the elevation id, so the review
  afterwards is a query.

---

## 4. Verification: no single `verified` flag

There is deliberately no `is_verified` boolean anywhere, and a test fails if
someone adds one. A single flag cannot say *what* was checked, cannot expire per
item (a trade licence renews annually, a national ID does not), cannot be
partially withdrawn when one document turns out to be forged, and cannot record
who decided on what evidence under which policy version.

Instead: independent `VerificationClaim` rows, each with its own evidence,
decision history and validity window. Expiry is evaluated at read time, so a
licence that lapsed at midnight is not still gating a capability at 08:00
because the nightly sweeper has not run.

Capabilities are gated on named claim sets in `verification/requirements.py`, so
the answer to "why can't I publish?" is a list:

```python
{"met": False, "missing_organisation": ["tin"], "missing_account": []}
```

Pre-incorporation organisations get a real tenant, a real workspace and real
members. What they lack is any capability gated behind an incorporation claim.
Ethiopian founders build for months before incorporating, and demanding a trade
licence at signup would exclude exactly the cohort this platform is for.

---

## 5. Administration is a tenant

The people who run Jebena are an organisation with teams, roles, memberships and
contexts, exactly like every customer. The only difference is
`kind = administration` and access to the `admin.*` half of the catalogue.

That uniformity means access reviews, joiner/leaver handling, audit queries and
every authorisation test work on administrators with no second implementation —
and a second implementation of authorisation, used only by the most privileged
accounts, would be the least exercised code in the system.

Seven teams, each owning its queues:

| Team | Sees | Notably cannot |
|---|---|---|
| `moderation` | profiles, campaigns, reports | touch money |
| `customer_service` | accounts, support cases | open identity evidence |
| `compliance` | AML, sanctions, suspicious activity | approve refunds |
| `identity` | identity documents — the only team that can | resolve compliance cases |
| `payments` | reconciliation, refunds, settlement | request *and* approve the same refund |
| `risk` | fraud patterns, campaign risk | move money |
| `audit` | everything | change anything, or grant roles |

`audit` is deliberately powerless and universally sighted; `identity` is
deliberately narrow and deeply sighted. The **Superadmin role does not include
`admin.audit.view`** — this looks like an oversight every time somebody reads
it, which is why it has a test with that sentence in the docstring.

### First administrator

`bootstrap_administration` creates **no accounts**. A bootstrap that mints a
privileged account with a known role is the shape of every default-credentials
incident there has ever been.

```bash
python manage.py bootstrap_administration      # idempotent, run every deploy
python manage.py grant_founder_admin --email you@example.et
```

The second command refuses to run once an administrator exists; from there the
correct path is an existing superadmin granting through the console, where the
two-person rule and the audit trail apply.

---

## 6. Audit

Two properties, both load-bearing:

**Append-only, enforced twice.** The model refuses updates and deletes; a
Postgres trigger refuses them again. The model guard catches the accidental
`.save()`. The trigger catches `.update()`, management commands, migrations and
`psql` — none of which call `Model.save()`. One guard is a convention; two, on
different layers, is a control.

**Tamper-evident.** Each row carries the hash of the row before it. Rewriting
history breaks the chain from that point, and `AuditEvent.verify_chain()` says
exactly where. This does not make tampering impossible — anyone who can rewrite
the table can recompute the chain — but it makes *silent* tampering impossible,
which is the property an investigation needs.

The log records that an identity document was viewed, by whom, under which case
— **never the document**. An audit log that accumulates copies of the things it
protects becomes the largest personal-data store in the system and the most
attractive thing to steal.

A failed audit write logs at ERROR and returns `None` rather than raising. That
is deliberate and slightly uncomfortable: a lock timeout must not turn every
authenticated request into a 500. Callers whose action genuinely must not stand
without its record pass `strict=True` and get the exception.

---

## 7. Crowdfunding mode — a documented conflict

The conceptual architecture specifies **investment crowdfunding only**, with
donation, reward and pre-order modes excluded from product scope. The earlier
briefs and the built system specify the **opposite**: reward/donation only, as
the compliance boundary.

This build resolves it the way the architecture's own Section H implies —
investment mode present but gated off until the licences exist:

- `FundingModel.EQUITY_INVESTMENT` exists, so the mode is representable,
  reviewable and testable.
- `JEBENA["INVESTMENT_CROWDFUNDING_ENABLED"]` defaults to `False` and
  `Campaign.clean()` refuses the mode while it is.
- Turning the flag on is **not sufficient**: a CHECK constraint requires every
  equity row to name the ECMA authorisation it was published under, so a flag
  flipped in error still produces a refused insert rather than an unlicensed
  offering.

Equity crowdfunding in Ethiopia requires a Crowdfunding Intermediary licence
under Directive No. 1009/2024, made under Capital Market Proclamation
No. 1248/2021. Until it is held, offering equity through this platform is
unlicensed securities intermediation. See [COMPLIANCE.md](COMPLIANCE.md).

---

## 8. Reading order

Start at `apps/authorisation/catalog.py` — it is the security boundary and
everything else refers to it. Then:

| File | What it settles |
|---|---|
| `authorisation/catalog.py` | what capabilities can exist |
| `authorisation/context.py` | how a request becomes an actor |
| `authorisation/services.py` | the five grant-time invariants |
| `authorisation/policy.py` | how a view declares what it needs |
| `organisations/schemas.py` | the private plane |
| `organisations/services.py` | provisioning, atomic across both planes |
| `verification/requirements.py` | what gates each capability |
| `administration/bootstrap.py` | teams, system roles, separation rules |
| `audit/services.py` | the one way to write to the log |
| `tests/test_authorisation.py` | 44 tests, all of them refusals |
