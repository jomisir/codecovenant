# Compliance

What Jebena Link does, what it deliberately does not do, and which gaps are
still open. This document is the reference for the boundaries the code enforces;
if you change one of those boundaries, change this file in the same commit.

---

## 1. The two tracks

### Track A — investor introductions

**No money at any point.**

1. No funds are collected, held, pooled or transmitted.
2. No securities are offered, issued or transferred.
3. All interest is expressed as a request for an introduction, not a commitment.
4. Investor accounts self-attest to professional/accredited standing before they
   can request an introduction. There is no public retail solicitation.
5. Community signal is non-allocative and cannot become allocative — no weight
   column, no amount column, no tier column, nothing that could be summed into a
   distribution.

**Enforced by:** `settings.JEBENA["INVESTOR_TRACK_HOLDS_FUNDS"] = False`;
`Cap.INTRO_REQUEST` gated on `InvestorProfile.accredited_attested_at`;
`apps/signals/models.py` carrying one row per person per company and nothing else.

### Track B — community crowdfunding

**Money is held.** This is the only place the platform touches third-party funds.

| Constraint | Where it is enforced |
|---|---|
| Reward/donation only — no shares, dividend, profit share or repayment | `FundingModel` one-value enum; `campaign.reward_model_only` rule; no equity column exists |
| A contribution must be acknowledged as *not an investment* | `CHECK (terms_ack)` on `campaigns_contribution` |
| Contributions are earmarked to the campaign the contributor chose | Every ledger row names one campaign; no operation moves funds between campaigns |
| Money history cannot be rewritten | Model guards **and** a Postgres trigger blocking UPDATE/DELETE on `campaigns_ledger_entry` |
| A payout needs two different people | `CHECK (approved_by <> requested_by)`; moderators hold no money capability |
| A live campaign was approved by a named person at a known time | `CHECK` on `campaigns_campaign` |
| Per-contribution and per-campaign caps | `CONTRIBUTION_MAX_BIRR`, `CAMPAIGN_MAX_TARGET_BIRR` |

**The need index is not allocative.** It changes the order campaigns appear in
and nothing else. `apps/scoring/rules.py::NEED` contains no `BLOCK` rules, and a
test asserts that it never will.

---

## 2. Capital markets — Proclamation No. 1248/2021

Ethiopia's capital market is regulated by the **Ethiopian Capital Market
Authority (ECMA)**. Its Capital Market Service Providers Licensing and
Supervision Directive names **Crowdfunding Intermediary** as a licensed
service-provider category (Art. 176), with a minimum net worth in the order of
ETB 6 million. Directive No. 1009/2024 governs securities offered through
crowdfunding.

**Track A** sits outside that perimeter: it is an information and introduction
layer, holds nothing, and issues nothing.

**Track B** is reward-based rather than securities-based, which is the
distinction that keeps it out of the securities regime. It nonetheless *holds
third-party funds*, which brings it inside the National Bank of Ethiopia's
payment-services perimeter and — depending on how ECMA reads a campaign — may
bring it inside the crowdfunding-intermediary category.

### Status: not yet licensed

Before Track B accepts real money from the public:

1. Operate collection through the licensed PSP (Chapa) under a documented
   agreement, with the platform never taking custody outside that arrangement.
2. Apply to the **ECMA regulatory sandbox** (open since August 2024) to trial the
   campaign mechanic under reduced regulatory burden.
3. Obtain a crowdfunding-intermediary licence if ECMA determines one is required.

`CROWDFUNDING_ENABLED=false` switches Track B off platform-wide. It is the
control to use if a regulator asks, and the `campaign.crowdfunding_enabled` rule
blocks every campaign the moment it is set.

---

## 3. Data protection — Proclamation No. 1321/2024

In force since 24 July 2024, supervised by the Ethiopian Communications
Authority.

| Obligation | How this build satisfies it |
|---|---|
| Lawful basis; freely given, specific consent | `ConsentRecord`, per purpose, per moment of collection. Terms and privacy are separate ticks; neither is pre-checked |
| Consent is withdrawable | Withdrawal supersedes rather than mutates, so the history is reconstructable |
| Purpose limitation | Publishing a profile and sharing contact details are **separate** consents. Agreeing to be listed is not agreeing to be phoned |
| Data minimisation | Traction is captured as **bands**, not exact figures. No national ID in the MVP. TIN is collected for verification only and is never serialised to a non-console audience |
| Data subject rights | Account export/delete; profiles soft-deleted on request |
| Security of processing | JWT in httpOnly cookies; documents private by default with explicit per-investor grants; IP allowlists on the operator console; automatic blocking after repeated failed logins |
| Accountability / audit | Append-only `AuditLog` with actor, action, subject, IP, country and user-agent. Update and delete blocked by a database trigger |
| Breach notification within 72 hours | Procedure in §6 below |

### Known gap: data localisation ⚠️

The Proclamation requires personal data collected in Ethiopia to be stored on
servers in Ethiopia.

**This build runs on foreign-hosted infrastructure.** That is a real,
undischarged compliance gap, disclosed here rather than hidden.

**Remediation:** move Postgres and object storage to Ethiopian-hosted
infrastructure before serving real users. `config/settings/prod.py` carries the
same note at the top of the file. No third-country transfer of personal data
occurs beyond this hosting gap, and AI features (if added) must run on
de-identified or founder-authored text only.

---

## 4. Other regulatory touchpoints

- **Business registration.** The trade licence number a founder supplies is
  cross-checked by a human reviewer against the Ministry of Trade and Regional
  Integration register. API integration is a roadmap item. The verification
  record stores the reference that was checked.
- **Tax identity (TIN).** Collected for verification only. Never displayed
  publicly and never returned by a non-console serializer.
- **Foreign exchange.** Diaspora investment is subject to NBE foreign-exchange
  rules. Out of scope; flagged for the roadmap.
- **Trade licence renewal.** Ethiopian trade licences renew annually, so the
  `risk.stale_verification` rule flags any verification over a year old.

---

## 5. Verification integrity

A verification badge without a verifier and a date is worse than no badge,
because it launders an unchecked claim into an apparently checked one.

The model makes an unattributed badge **impossible to represent**: a `CHECK`
constraint requires `verified_at` and a non-empty `verified_by_name` whenever
status is `verified`. The verifier's name is snapshotted onto the row so the
badge survives that person's account being deleted. `VerificationBadge.tsx`
falls through to "Not verified" if either is missing, so the UI cannot show one
either.

---

## 6. Incident procedure

On discovering a personal-data breach:

1. **Contain** — revoke affected sessions, add the source range to `IPBlock`,
   and set `CROWDFUNDING_ENABLED=false` if any money surface is implicated.
2. **Assess** — query `security_audit_log` for the affected subjects and the
   actions taken against them. The log is append-only, so it is admissible as a
   record of what happened.
3. **Notify** — the Ethiopian Communications Authority within **72 hours** of
   becoming aware, and affected data subjects without undue delay where the risk
   to them is high.
4. **Record** — the incident, its scope, and the remediation, in this repository.

---

## 7. What to say when a judge or regulator pushes back

**"Isn't this illegal without a licence?"**
For Track A, no: we hold no funds, issue no securities and take no binding
commitments — we are an information and introduction layer. For Track B, we do
hold contributions, and we say so plainly: it is reward-based rather than a
securities offering, it runs through a licensed PSP, and the path into ECMA's
perimeter runs through the regulatory sandbox first. The switch to turn it off is
one environment variable, and the code documents exactly where the line is.

**"Why would investors trust the profiles?"**
Because trust is scored, not asserted. Readiness is computed from verified
documents, the score visibly drops when claims are unverified, and the entire
rulebook is published at `/rules` so anyone can audit how the number is made.

**"Isn't this just a Telegram group?"**
Telegram groups are the status quo we researched, and they reproduce P1 and P2
perfectly: unstructured, network-gated, unverifiable. Structure is the product.

**"What about data protection?"**
Consent-stamped per purpose, minimised to bands rather than figures,
private-by-default documents with per-investor grants, and an append-only audit
log. Our known gap is data localisation, disclosed above with a stated
remediation.
