"""
Which claims a capability needs.

Declared here, in code, for the same reason the permission catalogue is: these
are the platform's regulatory posture, and they should change through review
rather than through somebody editing a row at midnight.

The pattern each requirement follows is "what would a regulator expect to have
been checked before this was allowed" — and the answer is written down, next to
the requirement, so a future reader can tell whether it still holds.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import ClaimSubject, ClaimType


@dataclass(frozen=True)
class Requirement:
    key: str
    label: str
    organisation_claims: tuple[str, ...] = ()
    account_claims: tuple[str, ...] = ()
    rationale: str = ""


REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        key="profile.publish",
        label="Publish a profile to the marketplace",
        organisation_claims=(ClaimType.TRADE_LICENCE, ClaimType.TIN),
        account_claims=(ClaimType.EMAIL,),
        rationale=(
            "A published profile is an invitation to do business. The minimum "
            "is that the business legally exists and can be found by the "
            "authorities that registered it."
        ),
    ),
    Requirement(
        key="introduction.receive",
        label="Receive investor introductions",
        organisation_claims=(ClaimType.TRADE_LICENCE, ClaimType.TIN, ClaimType.AUTHORISED_SIGNATORY),
        account_claims=(ClaimType.EMAIL, ClaimType.PHONE),
        rationale=(
            "An introduction leads to a private exchange of commercial "
            "information. Both sides should know who is authorised to speak for "
            "the company before that starts."
        ),
    ),
    Requirement(
        key="investor.act",
        label="Act as an investor",
        account_claims=(
            ClaimType.EMAIL, ClaimType.NATIONAL_ID, ClaimType.INVESTOR_SUITABILITY,
            ClaimType.SANCTIONS_SCREENING,
        ),
        rationale=(
            "Suitability and screening are the two checks that keep the "
            "introduction track outside the intermediation perimeter: the "
            "platform is confirming who it is introducing, not advising."
        ),
    ),
    Requirement(
        key="campaign.publish",
        label="Publish a crowdfunding campaign",
        organisation_claims=(
            ClaimType.TRADE_LICENCE, ClaimType.TIN, ClaimType.BANK_ACCOUNT,
            ClaimType.BENEFICIAL_OWNERSHIP, ClaimType.AUTHORISED_SIGNATORY,
        ),
        account_claims=(ClaimType.EMAIL, ClaimType.PHONE, ClaimType.NATIONAL_ID),
        rationale=(
            "A campaign collects money from the public. Beneficial ownership "
            "and a named signatory are what make the eventual disbursement "
            "traceable to a real, accountable party — the single thing most "
            "likely to be asked about after the fact."
        ),
    ),
    Requirement(
        key="disbursement.receive",
        label="Receive a disbursement",
        organisation_claims=(
            ClaimType.TRADE_LICENCE, ClaimType.TIN, ClaimType.BANK_ACCOUNT,
            ClaimType.BENEFICIAL_OWNERSHIP,
        ),
        account_claims=(ClaimType.NATIONAL_ID, ClaimType.SANCTIONS_SCREENING),
        rationale=(
            "The point where platform-held funds leave for a third party. "
            "Screening happens here as well as at onboarding because time "
            "passes between the two and lists change."
        ),
    ),
)

BY_KEY = {r.key: r for r in REQUIREMENTS}


def check(key: str, *, organisation=None, account=None) -> dict:
    """
    Whether a requirement is met, and if not, precisely what is missing.

    The return shape is the important part. `{"met": False}` on its own produces
    a support ticket; `{"missing_organisation": ["bank_account"]}` produces a
    user who uploads their bank letter.
    """
    from .models import VerificationClaim

    requirement = BY_KEY.get(key)
    if requirement is None:
        raise KeyError(f"Unknown verification requirement: {key!r}")

    missing_org = _missing(
        VerificationClaim.objects.filter(
            organisation=organisation, subject_kind=ClaimSubject.ORGANISATION
        ) if organisation is not None else VerificationClaim.objects.none(),
        requirement.organisation_claims,
    )
    missing_account = _missing(
        VerificationClaim.objects.filter(
            account=account, subject_kind=ClaimSubject.ACCOUNT
        ) if account is not None else VerificationClaim.objects.none(),
        requirement.account_claims,
    )
    return {
        "key": requirement.key,
        "label": requirement.label,
        "met": not missing_org and not missing_account,
        "missing_organisation": missing_org,
        "missing_account": missing_account,
        "rationale": requirement.rationale,
    }


def _missing(queryset, needed: tuple[str, ...]) -> list[str]:
    if not needed:
        return []
    current = {
        claim.claim_type
        for claim in queryset.filter(claim_type__in=needed)
        if claim.is_current
    }
    return sorted(set(needed) - current)


def describe_all(*, organisation=None, account=None) -> list[dict]:
    """Every requirement's state — what the onboarding checklist renders from."""
    return [check(r.key, organisation=organisation, account=account) for r in REQUIREMENTS]
