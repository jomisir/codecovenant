"""
Identity — one account per person, many contexts.

THE SHAPE
---------
A person has exactly one account, for their whole life on the platform. They do
not get a "founder account" and an "investor account"; they get one account that
can *act as* several things:

    account  ──┬── personal context          (acting as themselves)
               ├── organisation context      (acting for Abol Coffee PLC)
               ├── organisation context      (acting for a fund they advise)
               └── administration context    (acting as a moderator)

The alternative — a `role` column on the account — is what the earlier build
did, and it breaks the first time a person is both a founder and an angel
investor, which in Addis is the common case rather than the edge case. It also
makes "log in as the wrong thing" impossible to detect, because there is no
selected context to be wrong.

A context is *selected*, server-side, and every request carries the selection as
an opaque, signed identifier that the server re-validates. Nothing here trusts a
context, organisation id or role that arrived only from the client — see
`apps.authorisation.context`.

WHAT LIVES HERE AND WHAT DOES NOT
---------------------------------
Here: the account's own facts — how it authenticates, what it consented to, what
contexts it may select. Not here: what it may *do*. Every capability comes from
`apps.authorisation`, resolved against the selected context. Keeping those apart
is what stops permission logic from creeping back onto the user row.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------
class ContextKind(models.TextChoices):
    PERSONAL = "personal", "Personal"
    ORGANISATION = "organisation", "Organisation"
    ADMINISTRATION = "administration", "Administration"


class PersonalContext(models.Model):
    """
    The account acting as itself.

    Created once per account, on first login. This is what an individual angel
    investor, a job seeker or a member of the public browsing campaigns is
    using; it holds the personal-scope permissions from the catalogue and
    nothing organisational.

    It exists as a row rather than as an implicit default so that the audit
    trail can name it. "Acted in context X" is answerable for every request;
    "acted with no context" would not be.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="personal_context"
    )
    display_name = models.CharField(max_length=180, blank=True)
    headline = models.CharField(max_length=200, blank=True)
    # An account may be an individual investor without belonging to any firm.
    # This is a self-declaration; whether it is believed is a verification claim.
    declares_investor_intent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "identity_personal_context"

    def __str__(self) -> str:
        return f"personal context for {self.account_id}"


class ContextSelection(models.Model):
    """
    A server-side record of which context an account most recently chose.

    The session/JWT carries only this row's id. The server re-reads it on every
    request and re-checks that the membership behind it is still live, so a
    context selected an hour ago stops working the moment the membership ends —
    rather than lasting until the token expires.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="context_selections"
    )
    kind = models.CharField(max_length=16, choices=ContextKind.choices)
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.CASCADE,
        related_name="context_selections",
    )
    selected_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    # Recorded so a session that moves network can be spotted; not used to
    # authorise anything on its own.
    selected_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "identity_context_selection"
        ordering = ["-last_used_at"]
        indexes = [models.Index(fields=["account", "ended_at"])]
        constraints = [
            # A personal or administration context has no organisation; an
            # organisation context must have one. Enforced in the database so a
            # malformed row cannot be written by a script that skipped clean().
            models.CheckConstraint(
                condition=(
                    models.Q(kind="organisation", organisation__isnull=False)
                    | models.Q(kind__in=["personal", "administration"], organisation__isnull=True)
                ),
                name="identity_context_org_matches_kind",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.account_id} as {self.kind}{f'/{self.organisation_id}' if self.organisation_id else ''}"

    @property
    def is_open(self) -> bool:
        return self.ended_at is None


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------
class ConsentPurpose(models.TextChoices):
    """
    Purposes under Proclamation No. 1321/2024.

    Consent is per purpose. A single "I agree to everything" checkbox is not
    consent under the proclamation, and it is not what this platform asks for:
    an account can share a profile with investors while refusing analytics, and
    withdraw either without losing the other.
    """

    ACCOUNT = "account", "Operate my account"
    PROFILE_VISIBILITY = "profile_visibility", "Show my profile to other members"
    DISCLOSURE_SHARING = "disclosure_sharing", "Share my disclosure with investors I approve"
    CONTACT_BY_INVESTOR = "contact_by_investor", "Let approved investors contact me"
    IDENTITY_VERIFICATION = "identity_verification", "Verify my identity documents"
    MARKETING = "marketing", "Send me product news"
    ANALYTICS = "analytics", "Use my usage data to improve the product"
    CROSS_BORDER = "cross_border", "Process my data outside Ethiopia"


class ConsentGrant(models.Model):
    """
    One purpose, one decision, append-only.

    Withdrawal writes a *new* row rather than flipping the old one, so the
    history is intact: "consented on 3 Feb, withdrew on 19 Mar" is the record a
    data-protection enquiry asks for, and an updated boolean cannot answer it.
    `current_for()` reads the latest row per purpose.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consent_grants"
    )
    purpose = models.CharField(max_length=32, choices=ConsentPurpose.choices)
    granted = models.BooleanField()
    policy_version = models.CharField(max_length=32)
    # The exact wording shown, stored verbatim. A policy version string alone
    # does not prove what the person read if the document is later edited.
    statement_shown = models.TextField(blank=True)
    source = models.CharField(max_length=32, default="web")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "identity_consent_grant"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["account", "purpose", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.account_id} {self.purpose}={'yes' if self.granted else 'no'}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError(
                "ConsentGrant rows are append-only. Record a withdrawal as a new "
                "row so the consent history survives."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("ConsentGrant rows cannot be deleted.")

    @classmethod
    def current_for(cls, account) -> dict[str, bool]:
        """The latest decision per purpose for one account."""
        latest: dict[str, bool] = {}
        rows = cls.objects.filter(account=account).order_by("purpose", "-created_at")
        seen: set[str] = set()
        for row in rows:
            if row.purpose in seen:
                continue
            seen.add(row.purpose)
            latest[row.purpose] = row.granted
        return latest

    @classmethod
    def has_consent(cls, account, purpose: str) -> bool:
        row = (
            cls.objects.filter(account=account, purpose=purpose)
            .order_by("-created_at")
            .first()
        )
        return bool(row and row.granted)


# ---------------------------------------------------------------------------
# Authentication factors
# ---------------------------------------------------------------------------
class AuthenticatorKind(models.TextChoices):
    TOTP = "totp", "Authenticator app"
    WEBAUTHN = "webauthn", "Security key or passkey"
    SMS = "sms", "SMS code"
    RECOVERY_CODE = "recovery_code", "Recovery code"


class AuthenticatorEnrolment(models.Model):
    """
    Metadata about a second factor. Never the secret.

    TOTP seeds and WebAuthn private material do not belong in the control plane
    alongside everything the marketplace reads. What lives here is enough to
    answer "does this account have a working second factor, of what kind, since
    when" — which is what authorisation needs to gate a high-risk permission —
    and nothing that could be used to impersonate the factor.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="authenticators"
    )
    kind = models.CharField(max_length=16, choices=AuthenticatorKind.choices)
    label = models.CharField(max_length=80, blank=True)
    # An opaque handle into the credential store. Not a secret by itself.
    credential_ref = models.CharField(max_length=128, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "identity_authenticator"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["account", "revoked_at"])]

    def __str__(self) -> str:
        return f"{self.kind} for {self.account_id}"

    @property
    def is_live(self) -> bool:
        return self.confirmed_at is not None and self.revoked_at is None

    @classmethod
    def account_has_mfa(cls, account) -> bool:
        """
        Whether an account holds any confirmed strong factor.

        Recovery codes are excluded on purpose: they are a way back in after
        losing a factor, not a factor. Counting them would let an account
        satisfy an MFA requirement with a printout in a drawer.
        """
        return cls.objects.filter(
            account=account,
            confirmed_at__isnull=False,
            revoked_at__isnull=True,
        ).exclude(kind=AuthenticatorKind.RECOVERY_CODE).exists()


class SecurityEventKind(models.TextChoices):
    SIGN_IN = "sign_in", "Signed in"
    SIGN_IN_FAILED = "sign_in_failed", "Sign-in failed"
    SIGN_OUT = "sign_out", "Signed out"
    PASSWORD_CHANGED = "password_changed", "Password changed"
    PASSWORD_RESET = "password_reset", "Password reset"
    MFA_ENROLLED = "mfa_enrolled", "Second factor added"
    MFA_REMOVED = "mfa_removed", "Second factor removed"
    MFA_CHALLENGE_PASSED = "mfa_passed", "Second factor accepted"
    MFA_CHALLENGE_FAILED = "mfa_failed", "Second factor refused"
    CONTEXT_SWITCHED = "context_switched", "Switched context"
    EMAIL_CHANGED = "email_changed", "Email changed"
    SESSION_REVOKED = "session_revoked", "Session revoked"


class AccountSecurityEvent(models.Model):
    """
    Append-only account-security history, visible to the account holder.

    Distinct from the compliance audit trail in `apps.audit`: this is the
    "recent activity" list a person is entitled to see about their own account,
    and it deliberately contains nothing about anyone else.
    """

    id = models.BigAutoField(primary_key=True)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="security_events",
    )
    # Kept separately so a failed sign-in against a non-existent account still
    # records what was attempted, without creating the account.
    attempted_email = models.EmailField(blank=True)
    kind = models.CharField(max_length=24, choices=SecurityEventKind.choices)
    succeeded = models.BooleanField(default=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_country = models.CharField(max_length=2, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "identity_security_event"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["account", "-created_at"]),
            models.Index(fields=["kind", "-created_at"]),
            models.Index(fields=["ip_address", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.kind}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("AccountSecurityEvent rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("AccountSecurityEvent rows cannot be deleted.")
