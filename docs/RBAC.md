# Roles and capabilities

One capability matrix, in
[`backend/apps/accounts/roles.py`](../backend/apps/accounts/roles.py). Views,
serializers, the Django admin, the rules engine and the frontend all read from
it. Nothing re-implements a permission check with an inline role comparison —
if you find `if user.role == "admin"` anywhere in application code, it is a bug.

## The five roles

| Role | Purpose | Console? |
|---|---|---|
| `superadmin` | Owns the platform. The only role that can create console accounts, assign roles, and change the console IP allowlist. | yes |
| `admin` | Runs the platform day to day: users, verifications, campaign approval, and the money controls. | yes |
| `moderator` | Reviews and verifies content. **Holds no money capability at all.** | yes |
| `investor` | Discovers companies, signals interest, requests introductions. May contribute to a community campaign as a member of the public. | no |
| `startup` | A member of a startup tenant. Manages that tenant's profile, disclosure, documents and campaign; responds to introductions. | no |

Console roles are the ones subject to the IP allowlist.

## The separations that matter

These are the reasons the matrix is shaped the way it is. Each is covered by a
test in [`backend/tests/test_rbac.py`](../backend/tests/test_rbac.py).

### A moderator can never move money

`MONEY_CAPABILITIES` — approve a disbursement, execute a disbursement, refund a
contribution — never intersects the moderator's set. A moderator *can* suspend a
live campaign, because stopping harm should never wait for an administrator to
wake up; they simply cannot release funds.

### Only a superadmin changes the lock on the door

Admins can *view* the console IP allowlist; only a superadmin can change it. An
admin account that is compromised cannot widen the network from which the console
is reachable.

### Only a superadmin creates console accounts and assigns roles

The public registration endpoint refuses a console role regardless of what the
form sends. A superadmin also cannot change their own role — that takes a second
superadmin, so a single account cannot quietly demote the oversight.

### Introductions flow one way

An investor requests; a company responds. `INTRO_REQUEST` and `INTRO_RESPOND` are
never held by the same role.

### A payout needs two people

`requested_by` and `approved_by` must differ. Checked in
`apps/payments/services.py` for a clear error message, and again by a database
`CHECK` constraint so it holds even if the service layer is bypassed.

## Capability inheritance

```
superadmin ⊇ admin ⊇ moderator ⊇ base
investor  = base + investor surface
startup   = base + tenant surface
```

`base` is what any authenticated user holds: view published companies, read
published disclosure, view published campaigns.

## Using it in code

```python
from apps.accounts.permissions import HasCapability
from apps.accounts.roles import Cap

class DisbursementViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.DISBURSEMENT_APPROVE]
```

Or per method:

```python
    capability_map = {
        "GET": [Cap.SECURITY_IP_ALLOWLIST_VIEW],
        "POST": [Cap.SECURITY_IP_ALLOWLIST_MANAGE],
    }
```

On the frontend, the same matrix arrives on `/auth/me/` as a string list, and
the UI gates on `can(user, 'disbursement.approve')` rather than on a role name —
so the navigation and the API can never disagree about who may do what.

## Tenant roles are a different axis

`TenantMembership.tenant_role` (`owner` / `admin` / `member` / `viewer`) is a
member's standing *inside one organisation*, orthogonal to the platform role. A
`startup` platform role says what kind of account it is; the tenant role says
whether that person can invite colleagues or change the organisation's network
restrictions.
