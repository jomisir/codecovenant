"""
Appoint the first administrator.

    python manage.py grant_founder_admin --email you@example.et

Deliberately a shell command rather than part of `bootstrap_administration`.
Seeding a privileged account automatically means every deployment of this
codebase starts with the same known-privileged identity, which is the shape of
every default-credentials incident there has ever been.

It refuses to run once an administrator already exists — from that point the
correct path is for an existing superadmin to grant the role through the
console, where it is audited, attributable and subject to the two-person rule.
Recovering from "we lost every superadmin" is what `--force` and a reason are
for, and it writes a critical audit entry.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.administration.bootstrap import bootstrap
from apps.authorisation.models import Role, RoleAssignment, RoleKind
from apps.authorisation.services import grant_role
from apps.organisations.models import Membership, MembershipStatus, Organisation, OrganisationKind


class Command(BaseCommand):
    help = "Grant the Superadmin role to an existing account. For first setup and recovery only."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument(
            "--force", action="store_true",
            help="Grant even though administrators already exist. Requires --reason.",
        )
        parser.add_argument("--reason", default="", help="Why this out-of-band grant is needed.")

    @transaction.atomic
    def handle(self, *args, **options):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        email = options["email"].strip().lower()
        account = User.objects.filter(email=email).first()
        if account is None:
            raise CommandError(
                f"No account with email {email!r}. Have them sign up first, then run this."
            )

        bootstrap()
        org = Organisation.objects.filter(kind=OrganisationKind.ADMINISTRATION).first()
        role = Role.objects.filter(kind=RoleKind.ADMIN, name="Superadmin").first()
        if role is None:
            raise CommandError("Bootstrap did not produce a Superadmin role. This is a bug.")

        existing = RoleAssignment.objects.filter(role=role, revoked_at__isnull=True)
        if existing.exists() and not options["force"]:
            holders = ", ".join(
                RoleAssignment.objects.filter(role=role, revoked_at__isnull=True)
                .values_list("account__email", flat=True)[:5]
            )
            raise CommandError(
                "Administrators already exist "
                f"({holders}). Grant the role through the console so it is audited, "
                "or pass --force --reason='...' if every superadmin has been lost."
            )
        if options["force"] and not options["reason"].strip():
            raise CommandError("--force needs --reason explaining why.")

        Membership.objects.get_or_create(
            organisation=org, account=account,
            defaults={"status": MembershipStatus.ACTIVE, "job_title": "Administrator"},
        )
        # granted_by=None: the system granting. There is no actor to check
        # self-escalation against, which is exactly why this path is a shell
        # command and not an API endpoint.
        grant_role(
            organisation=None, account=account, role_id=role.id, granted_by=None,
            reason=options["reason"] or "first administrator appointed via shell",
        )

        from apps.audit.services import record

        record(
            action="founder_admin_granted", actor=account, subject_type="authz.Role",
            subject_id=str(role.id), severity="critical",
            reason=options["reason"] or "first administrator",
            detail={"email": email, "forced": bool(options["force"])},
        )
        self.stdout.write(self.style.SUCCESS(f"{email} is now a superadmin."))
        self.stdout.write(
            "Grant every further administrator through the console, where the "
            "two-person rule and the audit trail apply."
        )
