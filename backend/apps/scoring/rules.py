"""
The Jebena Link rulebook.

This file is the MVP's decision logic, written out as data. Six rulesets:

    readiness      0-100. What do we know about this company, and how much of it
                   has been checked by a human? This is the number that answers
                   research finding P2 — investors price missing information as
                   risk and charge for it in equity, so the score has to say
                   precisely what is missing, not just how much.
    publication    May this profile go live?
    introduction   May this investor request an introduction to this company?
    campaign       May this company open a community crowdfunding campaign?
                   The strictest set in the file — this is the track where the
                   platform holds other people's money.
    need           0-100. How acute is this campaign's need? Ranking only. It
                   changes which campaigns are seen first and never who receives
                   whose money.
    risk           Flags a reviewer should read before deciding anything.

Every rule states the remedy in the user's own terms, in English and Amharic.

Editing this file changes what the product will and will not allow, so keep the
comments accurate and keep the blocking rules boring and legible.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Facts, Rule, RuleSet, Severity


def _dec(value: Any) -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


def _has(facts: Facts, key: str) -> bool:
    value = facts.get(key)
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    if isinstance(value, bool):
        return value
    return bool(value)


# ===========================================================================
# 1. READINESS — the PRD §13 rubric, 100 points
# ===========================================================================
READINESS = RuleSet(
    name="readiness",
    title="Readiness score",
    description=(
        "What an investor can know about this company, weighted by how much of "
        "it has been independently checked. Claims count; verified claims count "
        "for more."
    ),
    rules=(
        # -- Identity and legality (30) -------------------------------------
        Rule(
            id="identity.licence_verified",
            group="Identity and legality",
            points=15,
            test=lambda f: bool(f.get("licence_document_verified")),
            pass_en="Business licence uploaded and verified.",
            pass_am="የንግድ ፈቃድ ተጭኖ ተረጋግጧል።",
            fail_en="Business licence is not verified.",
            fail_am="የንግድ ፈቃድ አልተረጋገጠም።",
            remedy_en="Upload your trade licence from the Ministry of Trade and Regional Integration. A reviewer checks it against the licence number you gave.",
            remedy_am="ከንግድና ቀጣናዊ ትስስር ሚኒስቴር ያገኙትን የንግድ ፈቃድ ይጫኑ። ገምጋሚ ከሰጡት የፈቃድ ቁጥር ጋር ያመሳክራል።",
            unlocks_en="Worth 15 points — the single largest item in the score.",
        ),
        Rule(
            id="identity.tin_verified",
            group="Identity and legality",
            points=8,
            test=lambda f: bool(f.get("tin_document_verified")),
            pass_en="TIN certificate verified.",
            pass_am="የግብር ከፋይ መለያ ቁጥር ተረጋግጧል።",
            fail_en="TIN certificate is not verified.",
            fail_am="የግብር ከፋይ መለያ ቁጥር አልተረጋገጠም።",
            remedy_en="Upload your TIN certificate. It is used for verification only and is never shown publicly.",
            remedy_am="የግብር ከፋይ መለያ ሰነድዎን ይጫኑ። ለማረጋገጫ ብቻ ነው የሚውለው፤ በአደባባይ አይታይም።",
            unlocks_en="Worth 8 points, and required before a crowdfunding campaign can open.",
        ),
        Rule(
            id="identity.basics_complete",
            group="Identity and legality",
            points=7,
            test=lambda f: (
                all(
                    _has(f, key)
                    for key in ("name_en", "sector", "stage", "region", "founded_year")
                ),
                {
                    "missing": [
                        key
                        for key in ("name_en", "sector", "stage", "region", "founded_year")
                        if not _has(f, key)
                    ]
                },
            ),
            pass_en="Company basics are complete.",
            pass_am="የኩባንያው መሠረታዊ መረጃ ተሟልቷል።",
            fail_en="Company basics are incomplete.",
            fail_am="የኩባንያው መሠረታዊ መረጃ አልተሟላም።",
            remedy_en="Fill in name, sector, stage, region and year founded.",
            remedy_am="ስም፣ ዘርፍ፣ ደረጃ፣ ክልል እና የተመሠረተበትን ዓመት ይሙሉ።",
            unlocks_en="Without these your company cannot be filtered into an investor's shortlist.",
        ),
        # -- Financial clarity (25) -----------------------------------------
        Rule(
            id="financial.revenue_declared",
            group="Financial clarity",
            points=10,
            test=lambda f: _has(f, "revenue_band"),
            pass_en="Revenue band declared.",
            pass_am="የገቢ መጠን ተገልጿል።",
            fail_en="No revenue band declared.",
            fail_am="የገቢ መጠን አልተገለጸም።",
            remedy_en="Choose a monthly revenue band. Bands, not exact figures — you disclose the range, not your books.",
            remedy_am="የወርሃዊ ገቢ ደረጃ ይምረጡ። ትክክለኛ አኃዝ ሳይሆን ክልል ብቻ ነው የሚጠየቀው።",
            unlocks_en="Investors filter on this. Leaving it blank removes you from most searches.",
        ),
        Rule(
            id="financial.summary_uploaded",
            group="Financial clarity",
            points=8,
            test=lambda f: bool(f.get("financial_summary_uploaded")),
            pass_en="Financial summary uploaded.",
            pass_am="የፋይናንስ ማጠቃለያ ተጭኗል።",
            fail_en="No financial summary uploaded.",
            fail_am="የፋይናንስ ማጠቃለያ አልተጫነም።",
            remedy_en="Upload a one-page financial summary. It stays private until you grant a named investor access.",
            remedy_am="የአንድ ገጽ የፋይናንስ ማጠቃለያ ይጫኑ። ለተወሰነ ባለሀብት ፈቃድ እስኪሰጡ ድረስ በሚስጥር ይቀመጣል።",
        ),
        Rule(
            id="financial.summary_verified",
            group="Financial clarity",
            points=7,
            test=lambda f: bool(f.get("financial_summary_verified")),
            pass_en="Financial summary verified by a reviewer.",
            pass_am="የፋይናንስ ማጠቃለያው በገምጋሚ ተረጋግጧል።",
            fail_en="Financial summary has not been verified.",
            fail_am="የፋይናንስ ማጠቃለያው አልተረጋገጠም።",
            remedy_en="Submit the uploaded summary for review.",
            remedy_am="የተጫነውን ማጠቃለያ ለግምገማ ያስገቡ።",
        ),
        # -- Traction evidence (20) -----------------------------------------
        Rule(
            id="traction.customers_declared",
            group="Traction evidence",
            points=7,
            test=lambda f: _has(f, "customer_band"),
            pass_en="Customer count declared.",
            pass_am="የደንበኞች ብዛት ተገልጿል።",
            fail_en="No customer count declared.",
            fail_am="የደንበኞች ብዛት አልተገለጸም።",
            remedy_en="Choose a customer band. Zero is a valid answer and scores the same as any other.",
            remedy_am="የደንበኞች ደረጃ ይምረጡ። ዜሮም ትክክለኛ መልስ ነው፤ እኩል ነጥብ ያገኛል።",
        ),
        Rule(
            id="traction.growth_declared",
            group="Traction evidence",
            points=5,
            test=lambda f: _has(f, "growth_trend"),
            pass_en="Growth trend declared.",
            pass_am="የዕድገት አዝማሚያ ተገልጿል።",
            fail_en="No growth trend declared.",
            fail_am="የዕድገት አዝማሚያ አልተገለጸም።",
            remedy_en="Say whether you are growing, flat or declining. An honest 'flat' costs you nothing here.",
            remedy_am="እያደጉ፣ በተመሳሳይ ደረጃ ወይም እየቀነሱ መሆንዎን ይግለጹ። 'በተመሳሳይ ደረጃ' ማለት ነጥብ አያሳጣዎትም።",
        ),
        Rule(
            id="traction.milestone_described",
            group="Traction evidence",
            points=8,
            test=lambda f: len(str(f.get("key_milestone") or "").strip()) >= 40,
            pass_en="A key milestone is described.",
            pass_am="ዋና ስኬት ተገልጿል።",
            fail_en="No key milestone described.",
            fail_am="ዋና ስኬት አልተገለጸም።",
            remedy_en="Describe one concrete thing you achieved, in at least a couple of sentences.",
            remedy_am="ያሳኩትን አንድ ተጨባጭ ነገር ቢያንስ በሁለት ዓረፍተ ነገር ይግለጹ።",
        ),
        # -- Team (10) ------------------------------------------------------
        Rule(
            id="team.complete",
            group="Team",
            points=10,
            test=lambda f: (
                bool(f.get("team_size")) and int(f.get("team_members_listed") or 0) >= 1,
                {
                    "team_size": f.get("team_size"),
                    "members_listed": f.get("team_members_listed"),
                },
            ),
            pass_en="Team size and at least one named founder are on file.",
            pass_am="የቡድኑ መጠንና ቢያንስ አንድ መስራች ተመዝግቧል።",
            fail_en="Team information is incomplete.",
            fail_am="የቡድኑ መረጃ አልተሟላም።",
            remedy_en="Add your team size and list at least one founder with their role.",
            remedy_am="የቡድንዎን መጠን ያስገቡና ቢያንስ አንድ መስራች ከሚናቸው ጋር ይዘርዝሩ።",
            unlocks_en="Investors told us they back people first. An unnamed team reads as a red flag.",
        ),
        # -- Ask clarity (15) -----------------------------------------------
        Rule(
            id="ask.amount_and_terms",
            group="The ask",
            points=8,
            test=lambda f: _dec(f.get("capital_sought_birr")) > 0,
            pass_en="Capital sought is stated.",
            pass_am="የሚፈለገው ካፒታል ተገልጿል።",
            fail_en="Capital sought is not stated.",
            fail_am="የሚፈለገው ካፒታል አልተገለጸም።",
            remedy_en="State how much you are looking to raise, in birr.",
            remedy_am="ለማሰባሰብ የሚፈልጉትን መጠን በብር ይግለጹ።",
        ),
        Rule(
            id="ask.use_of_funds",
            group="The ask",
            points=7,
            test=lambda f: len(str(f.get("use_of_funds") or "").strip()) >= 60,
            pass_en="Use of funds is described.",
            pass_am="የገንዘቡ አጠቃቀም ተብራርቷል።",
            fail_en="Use of funds is not described.",
            fail_am="የገንዘቡ አጠቃቀም አልተብራራም።",
            remedy_en="Explain what the money is for, itemised. This is the field investors read most closely.",
            remedy_am="ገንዘቡ ለምን እንደሚውል በዝርዝር ያብራሩ። ባለሀብቶች በጥንቃቄ የሚያነቡት ይህንን ነው።",
        ),
    ),
)


# ===========================================================================
# 2. PUBLICATION — may this profile go live?
# ===========================================================================
PUBLICATION = RuleSet(
    name="publication",
    title="Publication eligibility",
    description="Checks a profile must pass before it is visible to investors.",
    rules=(
        Rule(
            id="publish.consent_given",
            group="Consent",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("consent_profile_publication")),
            pass_en="Consent to publish this profile is on file.",
            pass_am="መገለጫውን ለማተም ፈቃድ ተሰጥቷል።",
            fail_en="Nobody has consented to publishing this profile.",
            fail_am="መገለጫውን ለማተም ፈቃድ አልተሰጠም።",
            remedy_en="An owner of the organisation must give publication consent in account settings.",
            remedy_am="የድርጅቱ ባለቤት በመለያ ቅንብሮች ውስጥ የህትመት ፈቃድ መስጠት አለበት።",
        ),
        Rule(
            id="publish.identity_present",
            group="Identity",
            severity=Severity.BLOCK,
            test=lambda f: _has(f, "name_en") and _has(f, "sector") and _has(f, "stage"),
            pass_en="Company is identifiable.",
            pass_am="ኩባንያው መለየት ይቻላል።",
            fail_en="Name, sector and stage are all required before publishing.",
            fail_am="ከመታተሙ በፊት ስም፣ ዘርፍ እና ደረጃ ያስፈልጋሉ።",
            remedy_en="Complete the company basics section.",
            remedy_am="የኩባንያውን መሠረታዊ መረጃ ክፍል ያሟሉ።",
        ),
        Rule(
            id="publish.readiness_threshold",
            group="Readiness",
            severity=Severity.BLOCK,
            test=lambda f: (
                int(f.get("readiness_score") or 0) >= int(f.get("readiness_publish_threshold") or 45),
                {
                    "readiness_score": f.get("readiness_score"),
                    "threshold": f.get("readiness_publish_threshold"),
                },
            ),
            pass_en="Readiness score meets the publication threshold.",
            pass_am="የዝግጁነት ነጥቡ ለህትመት የሚያስፈልገውን ደረጃ አሟልቷል።",
            fail_en="Readiness score is below the publication threshold.",
            fail_am="የዝግጁነት ነጥቡ ከሚያስፈልገው ደረጃ በታች ነው።",
            remedy_en="Work through the checklist on your dashboard. The largest missing item is listed first.",
            remedy_am="በዳሽቦርድዎ ላይ ያለውን ዝርዝር ይሙሉ። በጣም አስፈላጊው የጎደለ ነገር መጀመሪያ ተዘርዝሯል።",
        ),
        Rule(
            id="publish.required_disclosure",
            group="Disclosure",
            severity=Severity.BLOCK,
            test=lambda f: (
                int(f.get("required_disclosure_missing") or 0) == 0,
                {"missing": f.get("required_disclosure_missing_keys") or []},
            ),
            pass_en="Every required disclosure field is answered.",
            pass_am="ሁሉም አስፈላጊ የመረጃ መስኮች ተሞልተዋል።",
            fail_en="Required disclosure fields are unanswered.",
            fail_am="አስፈላጊ የመረጃ መስኮች አልተሞሉም።",
            remedy_en="Answer the fields marked required. An honest 'no' is an answer; a blank is not.",
            remedy_am="'ያስፈልጋል' የተባሉትን መስኮች ይሙሉ። 'የለም' የሚል መልስ ተቀባይነት አለው፤ ባዶ መተው ግን አይደለም።",
        ),
        Rule(
            id="publish.tenant_active",
            group="Organisation",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("tenant_active", True)),
            pass_en="Organisation is active.",
            pass_am="ድርጅቱ ንቁ ነው።",
            fail_en="The owning organisation is suspended or closed.",
            fail_am="ባለቤት የሆነው ድርጅት ታግዷል ወይም ተዘግቷል።",
            remedy_en="Contact support@jebena.link to restore the organisation.",
            remedy_am="ድርጅቱን ለማስመለስ support@jebena.link ያግኙ።",
        ),
        Rule(
            id="publish.licence_uploaded",
            group="Identity",
            severity=Severity.WARN,
            test=lambda f: bool(f.get("licence_document_uploaded")),
            pass_en="A business licence is on file.",
            pass_am="የንግድ ፈቃድ ተመዝግቧል።",
            fail_en="No business licence on file.",
            fail_am="የንግድ ፈቃድ አልተመዘገበም።",
            remedy_en="You can publish without one, but your profile will carry an unverified marker.",
            remedy_am="ያለሱ ማተም ይችላሉ፤ ነገር ግን መገለጫዎ 'ያልተረጋገጠ' የሚል ምልክት ይኖረዋል።",
        ),
    ),
)


# ===========================================================================
# 3. INTRODUCTION — may this investor ask for an introduction?
# ===========================================================================
INTRODUCTION = RuleSet(
    name="introduction",
    title="Introduction eligibility",
    description=(
        "Track A gate. No money is involved at any point; these checks exist so "
        "an introduction is between two identified, consenting parties."
    ),
    rules=(
        Rule(
            id="intro.investor_accredited",
            group="Investor",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("investor_accredited")),
            pass_en="Investor has attested to professional investor status.",
            pass_am="ባለሀብቱ የባለሙያ ባለሀብትነት ማረጋገጫ ሰጥቷል።",
            fail_en="Investor has not attested to professional investor status.",
            fail_am="ባለሀብቱ የባለሙያ ባለሀብትነት ማረጋገጫ አልሰጠም።",
            remedy_en="Complete the investor attestation in your profile. Jebena Link does not solicit retail investors.",
            remedy_am="በመገለጫዎ ውስጥ የባለሀብት ማረጋገጫውን ያጠናቅቁ። ጀበና ሊንክ ተራ ግለሰብ ባለሀብቶችን አይጋብዝም።",
        ),
        Rule(
            id="intro.consent_recorded",
            group="Consent",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("contact_sharing_consent")),
            pass_en="Consent to exchange contact details is recorded.",
            pass_am="የመገናኛ መረጃ ለመለዋወጥ ፈቃድ ተመዝግቧል።",
            fail_en="Consent to exchange contact details has not been given.",
            fail_am="የመገናኛ መረጃ ለመለዋወጥ ፈቃድ አልተሰጠም።",
            remedy_en="Tick the consent box on the introduction form.",
            remedy_am="በመተዋወቂያ ቅጹ ላይ ያለውን የፈቃድ ሳጥን ምልክት ያድርጉ።",
        ),
        Rule(
            id="intro.startup_published",
            group="Startup",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("startup_published")),
            pass_en="Startup profile is published.",
            pass_am="የጀማሪ ድርጅቱ መገለጫ ታትሟል።",
            fail_en="This startup is not published.",
            fail_am="ይህ ጀማሪ ድርጅት አልታተመም።",
            remedy_en="Only published companies can receive introductions.",
            remedy_am="መተዋወቂያ መቀበል የሚችሉት የታተሙ ኩባንያዎች ብቻ ናቸው።",
        ),
        Rule(
            id="intro.no_open_request",
            group="Duplicate",
            severity=Severity.BLOCK,
            test=lambda f: not f.get("has_open_intro_request"),
            pass_en="No introduction is already open with this company.",
            pass_am="ከዚህ ኩባንያ ጋር የተከፈተ መተዋወቂያ የለም።",
            fail_en="You already have an introduction request open with this company.",
            fail_am="ከዚህ ኩባንያ ጋር አስቀድሞ የተከፈተ የመተዋወቂያ ጥያቄ አለዎት።",
            remedy_en="Wait for the founder to respond, or withdraw the open request first.",
            remedy_am="መስራቹ እስኪመልስ ይጠብቁ፤ ወይም የተከፈተውን ጥያቄ መጀመሪያ ያንሱ።",
        ),
        Rule(
            id="intro.message_substantive",
            group="Quality",
            severity=Severity.WARN,
            test=lambda f: len(str(f.get("message") or "").strip()) >= 40,
            pass_en="The message says who you are and what you want to discuss.",
            pass_am="መልእክቱ ማንነትዎንና ሊወያዩበት የሚፈልጉትን ይገልጻል።",
            fail_en="The message is very short.",
            fail_am="መልእክቱ በጣም አጭር ነው።",
            remedy_en="Founders accept far more introductions when the first message is specific.",
            remedy_am="የመጀመሪያው መልእክት ግልጽ ሲሆን መስራቾች ብዙ ጊዜ ይቀበላሉ።",
        ),
    ),
)


# ===========================================================================
# 4. CAMPAIGN — may this company hold the public's money?
# ===========================================================================
CAMPAIGN = RuleSet(
    name="campaign",
    title="Crowdfunding eligibility",
    description=(
        "Track B gate — the strictest set in the rulebook, because this is the "
        "only place Jebena Link holds money that belongs to somebody else. "
        "Every blocking rule here protects a contributor, not the platform."
    ),
    rules=(
        Rule(
            id="campaign.crowdfunding_enabled",
            group="Platform",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("crowdfunding_enabled")),
            pass_en="Community crowdfunding is open.",
            pass_am="የማህበረሰብ የገንዘብ ማሰባሰብ ክፍት ነው።",
            fail_en="Community crowdfunding is closed platform-wide.",
            fail_am="የማህበረሰብ የገንዘብ ማሰባሰብ በመላው መድረኩ ተዘግቷል።",
            remedy_en="This is a platform-level setting. Contact the Jebena Link team.",
            remedy_am="ይህ የመድረኩ ቅንብር ነው። የጀበና ሊንክ ቡድንን ያግኙ።",
        ),
        Rule(
            id="campaign.reward_model_only",
            group="Compliance",
            severity=Severity.BLOCK,
            test=lambda f: str(f.get("funding_model") or "") == "reward_donation",
            pass_en="Campaign is reward and donation based.",
            pass_am="ዘመቻው በሽልማትና በልገሳ ላይ የተመሠረተ ነው።",
            fail_en="Only reward and donation based campaigns are permitted.",
            fail_am="የሚፈቀዱት በሽልማትና በልገሳ ላይ የተመሠረቱ ዘመቻዎች ብቻ ናቸው።",
            remedy_en="Offering shares, dividends, profit share or repayment makes this a securities offering, which needs an ECMA licence Jebena Link does not hold.",
            remedy_am="አክሲዮን፣ ትርፍ ወይም ብድር መመለስ ማቅረብ የዋስትና ሰነድ ሽያጭ ያደርገዋል፤ ለዚህ ጀበና ሊንክ የሌለው የECMA ፈቃድ ያስፈልጋል።",
        ),
        Rule(
            id="campaign.startup_verified",
            group="Verification",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("startup_verified")),
            pass_en="Company has been verified by a reviewer.",
            pass_am="ኩባንያው በገምጋሚ ተረጋግጧል።",
            fail_en="Company has not been verified.",
            fail_am="ኩባንያው አልተረጋገጠም።",
            remedy_en="A person cannot be asked to fund a company nobody has checked. Submit for verification first.",
            remedy_am="ማንም ያላረጋገጠውን ኩባንያ እንዲደግፉ ሰዎችን መጠየቅ አይቻልም። መጀመሪያ ለማረጋገጫ ያስገቡ።",
        ),
        Rule(
            id="campaign.licence_verified",
            group="Verification",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("licence_document_verified")),
            pass_en="Business licence is verified.",
            pass_am="የንግድ ፈቃዱ ተረጋግጧል።",
            fail_en="Business licence is not verified.",
            fail_am="የንግድ ፈቃዱ አልተረጋገጠም።",
            remedy_en="Upload the trade licence and have it verified before asking the public for money.",
            remedy_am="ከሕዝብ ገንዘብ ከመጠየቅዎ በፊት የንግድ ፈቃድዎን ጭነው ያረጋግጡ።",
        ),
        Rule(
            id="campaign.tin_verified",
            group="Verification",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("tin_document_verified")),
            pass_en="TIN is verified.",
            pass_am="የግብር ከፋይ መለያ ተረጋግጧል።",
            fail_en="TIN is not verified.",
            fail_am="የግብር ከፋይ መለያ አልተረጋገጠም።",
            remedy_en="Funds are paid to a taxable, registered entity. Verify the TIN first.",
            remedy_am="ገንዘቡ ግብር ለሚከፍል የተመዘገበ ድርጅት ነው የሚከፈለው። መጀመሪያ የግብር መለያውን ያረጋግጡ።",
        ),
        Rule(
            id="campaign.readiness_threshold",
            group="Readiness",
            severity=Severity.BLOCK,
            test=lambda f: (
                int(f.get("readiness_score") or 0)
                >= int(f.get("readiness_campaign_threshold") or 70),
                {
                    "readiness_score": f.get("readiness_score"),
                    "threshold": f.get("readiness_campaign_threshold"),
                },
            ),
            pass_en="Readiness score meets the crowdfunding threshold.",
            pass_am="የዝግጁነት ነጥቡ ለገንዘብ ማሰባሰብ የሚያስፈልገውን ደረጃ አሟልቷል።",
            fail_en="Readiness score is below the crowdfunding threshold.",
            fail_am="የዝግጁነት ነጥቡ ለገንዘብ ማሰባሰብ ከሚያስፈልገው በታች ነው።",
            remedy_en="The bar is higher here than for publication, because contributors are putting real money behind what your profile says.",
            remedy_am="እዚህ ያለው መስፈርት ከህትመት ይልቅ ከፍ ያለ ነው፤ ምክንያቱም ደጋፊዎች በመገለጫዎ ላይ ተመስርተው እውነተኛ ገንዘብ ያወጣሉ።",
        ),
        Rule(
            id="campaign.payout_account",
            group="Payout",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("has_payout_account")),
            pass_en="A payout bank account is on file.",
            pass_am="የክፍያ መቀበያ የባንክ ሒሳብ ተመዝግቧል።",
            fail_en="No payout bank account on file.",
            fail_am="የክፍያ መቀበያ የባንክ ሒሳብ አልተመዘገበም።",
            remedy_en="Add the company bank account that will receive the funds. It must be in the company's name, not a personal account.",
            remedy_am="ገንዘቡን የሚቀበለውን የኩባንያውን የባንክ ሒሳብ ያስገቡ። በኩባንያው ስም መሆን አለበት፤ የግል ሒሳብ አይሆንም።",
        ),
        Rule(
            id="campaign.target_within_cap",
            group="Limits",
            severity=Severity.BLOCK,
            test=lambda f: (
                Decimal("0") < _dec(f.get("target_birr")) <= _dec(f.get("campaign_max_target_birr")),
                {
                    "target_birr": str(_dec(f.get("target_birr"))),
                    "cap_birr": str(_dec(f.get("campaign_max_target_birr"))),
                },
            ),
            pass_en="Target is within the platform cap.",
            pass_am="ግቡ ከመድረኩ ገደብ ውስጥ ነው።",
            fail_en="Target is outside the permitted range.",
            fail_am="ግቡ ከተፈቀደው ክልል ውጪ ነው።",
            remedy_en="Lower the target to the platform cap, or raise the balance from investors through an introduction instead.",
            remedy_am="ግቡን ወደ መድረኩ ገደብ ዝቅ ያድርጉ፤ ወይም ቀሪውን በመተዋወቂያ በኩል ከባለሀብቶች ያሰባስቡ።",
        ),
        Rule(
            id="campaign.use_of_funds",
            group="Disclosure",
            severity=Severity.BLOCK,
            test=lambda f: len(str(f.get("campaign_use_of_funds") or "").strip()) >= 80,
            pass_en="Use of funds is itemised.",
            pass_am="የገንዘቡ አጠቃቀም በዝርዝር ተቀምጧል።",
            fail_en="Use of funds is missing or too thin.",
            fail_am="የገንዘቡ አጠቃቀም አልተገለጸም ወይም በቂ አይደለም።",
            remedy_en="Contributors are entitled to know what their money buys. Itemise it.",
            remedy_am="ደጋፊዎች ገንዘባቸው ለምን እንደሚውል የማወቅ መብት አላቸው። በዝርዝር ያስቀምጡ።",
        ),
        Rule(
            id="campaign.delivery_commitment",
            group="Disclosure",
            severity=Severity.BLOCK,
            test=lambda f: len(str(f.get("delivery_commitment") or "").strip()) >= 40,
            pass_en="What contributors receive is stated.",
            pass_am="ደጋፊዎች የሚያገኙት ተገልጿል።",
            fail_en="What contributors receive is not stated.",
            fail_am="ደጋፊዎች የሚያገኙት አልተገለጸም።",
            remedy_en="State what a contributor gets and by when — even if it is only public thanks.",
            remedy_am="ደጋፊ ምን እንደሚያገኝና መቼ እንደሆነ ይግለጹ — ምስጋና ብቻ ቢሆንም እንኳ።",
        ),
        Rule(
            id="campaign.consent_crowdfunding",
            group="Consent",
            severity=Severity.BLOCK,
            test=lambda f: bool(f.get("consent_crowdfunding")),
            pass_en="The organisation has consented to crowdfunding terms.",
            pass_am="ድርጅቱ የገንዘብ ማሰባሰብ ውሎችን ተቀብሏል።",
            fail_en="Crowdfunding terms have not been accepted.",
            fail_am="የገንዘብ ማሰባሰብ ውሎች አልተቀበሉም።",
            remedy_en="An owner must accept the crowdfunding terms, including the refund obligation.",
            remedy_am="ባለቤቱ የገንዘብ ማሰባሰብ ውሎችን፣ የተመላሽ ግዴታውን ጨምሮ መቀበል አለበት።",
        ),
        Rule(
            id="campaign.duration_reasonable",
            group="Limits",
            severity=Severity.WARN,
            test=lambda f: 7 <= int(f.get("duration_days") or 0) <= 90,
            pass_en="Campaign runs for a sensible period.",
            pass_am="ዘመቻው ተመጣጣኝ ጊዜ ይወስዳል።",
            fail_en="Campaign duration is unusual.",
            fail_am="የዘመቻው ቆይታ ያልተለመደ ነው።",
            remedy_en="Between 7 and 90 days works best. Shorter looks rushed; longer loses momentum.",
            remedy_am="ከ7 እስከ 90 ቀናት የተሻለ ነው። አጭሩ የችኮላ ስሜት ይፈጥራል፤ ረጅሙ ደግሞ ትኩረት ያጣል።",
        ),
    ),
)


# ===========================================================================
# 5. NEED — how acute is this campaign's need? Ranking only.
# ===========================================================================
#
# This is where "for local Ethiopians' advantage" is actually implemented. The
# index decides which campaigns appear first, so it favours the companies that
# most need reach and are least likely to get it through the existing informal
# network: companies outside Addis, earlier-stage companies, companies creating
# local jobs and substituting imports, and campaigns running out of time.
#
# It has no effect whatsoever on where anyone's money goes. A contribution is
# earmarked to the campaign the contributor chose, always.
NEED = RuleSet(
    name="need",
    title="Need index",
    description=(
        "Ranking input for the community campaign feed. Surfaces the companies "
        "least served by the existing who-do-you-know network. Never allocative."
    ),
    rules=(
        Rule(
            id="need.outside_addis",
            group="Reach",
            points=20,
            test=lambda f: not bool(f.get("is_addis")),
            pass_en="Based outside Addis Ababa, where investor networks are thinnest.",
            pass_am="ከአዲስ አበባ ውጪ የሚገኝ፤ የባለሀብቶች ትስስር በጣም ውስን በሆነበት።",
            fail_en="Based in Addis Ababa.",
            fail_am="በአዲስ አበባ የሚገኝ።",
        ),
        Rule(
            id="need.early_stage",
            group="Stage",
            points=15,
            test=lambda f: str(f.get("stage") or "") in {"idea", "prototype"},
            pass_en="Early stage, before revenue makes bank finance possible.",
            pass_am="ገቢ ከመጀመሩ በፊት ያለ የመጀመሪያ ደረጃ።",
            fail_en="Past the earliest stage.",
            fail_am="ከመጀመሪያው ደረጃ አልፏል።",
        ),
        Rule(
            id="need.local_jobs",
            group="Local benefit",
            points=20,
            test=lambda f: int(f.get("jobs_created") or 0) >= 3,
            pass_en="Creates local jobs.",
            pass_am="የአካባቢ የሥራ ዕድል ይፈጥራል።",
            fail_en="No local job creation declared.",
            fail_am="የአካባቢ የሥራ ዕድል መፍጠር አልተገለጸም።",
            remedy_en="Declare how many people you employ locally.",
            remedy_am="በአካባቢው ስንት ሰዎችን እንደሚቀጥሩ ይግለጹ።",
        ),
        Rule(
            id="need.import_substitution",
            group="Local benefit",
            points=15,
            test=lambda f: bool(f.get("import_substitution")),
            pass_en="Produces locally what would otherwise be imported.",
            pass_am="በሌላ መንገድ ከውጭ የሚገባውን በአገር ውስጥ ያመርታል።",
            fail_en="Not declared as import substituting.",
            fail_am="ከውጭ ምርት ተኪ መሆኑ አልተገለጸም።",
        ),
        Rule(
            id="need.underserved_founder",
            group="Local benefit",
            points=10,
            test=lambda f: bool(f.get("women_led")) or bool(f.get("youth_led")),
            pass_en="Women-led or youth-led.",
            pass_am="በሴት ወይም በወጣት የሚመራ።",
            fail_en="Not declared as women-led or youth-led.",
            fail_am="በሴት ወይም በወጣት የሚመራ መሆኑ አልተገለጸም።",
        ),
        Rule(
            id="need.funding_gap",
            group="Urgency",
            points=10,
            test=lambda f: (
                int(f.get("progress_pct") or 0) < 50,
                {"progress_pct": f.get("progress_pct")},
            ),
            pass_en="Less than half funded.",
            pass_am="ከግማሽ በታች ተሰብስቧል።",
            fail_en="More than half funded already.",
            fail_am="ከግማሽ በላይ ተሰብስቧል።",
        ),
        Rule(
            id="need.deadline_pressure",
            group="Urgency",
            points=10,
            test=lambda f: (
                0 < int(f.get("days_remaining") or 999) <= 14,
                {"days_remaining": f.get("days_remaining")},
            ),
            pass_en="Two weeks or less remaining.",
            pass_am="ሁለት ሳምንት ወይም ከዚያ በታች ቀርቷል።",
            fail_en="More than two weeks remaining.",
            fail_am="ከሁለት ሳምንት በላይ ቀርቷል።",
        ),
    ),
)


# ===========================================================================
# 6. RISK — what a reviewer should read before deciding
# ===========================================================================
RISK = RuleSet(
    name="risk",
    title="Risk flags",
    description="Signals for the moderator queue. Advisory, never automatic.",
    rules=(
        Rule(
            id="risk.claims_without_evidence",
            group="Evidence",
            severity=Severity.WARN,
            test=lambda f: not (
                _dec(f.get("capital_sought_birr")) > Decimal("1000000")
                and not f.get("financial_summary_uploaded")
            ),
            pass_en="Large ask is backed by a financial summary.",
            pass_am="ትልቁ ጥያቄ በፋይናንስ ማጠቃለያ ተደግፏል።",
            fail_en="Over 1M ETB is being sought with no financial summary uploaded.",
            fail_am="ከ1 ሚሊዮን ብር በላይ እየተጠየቀ ነው፤ የፋይናንስ ማጠቃለያ ግን አልተጫነም።",
            remedy_en="Ask the founder for a financial summary before verifying.",
            remedy_am="ከማረጋገጥዎ በፊት ከመስራቹ የፋይናንስ ማጠቃለያ ይጠይቁ።",
        ),
        Rule(
            id="risk.unverified_but_signalled",
            group="Evidence",
            severity=Severity.WARN,
            test=lambda f: not (
                int(f.get("signal_count") or 0) >= 15 and not f.get("startup_verified")
            ),
            pass_en="Signal level is consistent with verification status.",
            pass_am="የድጋፍ መጠኑ ከማረጋገጫ ሁኔታው ጋር ይጣጣማል።",
            fail_en="High community signal on an unverified company.",
            fail_am="ያልተረጋገጠ ኩባንያ ከፍተኛ የማህበረሰብ ድጋፍ አግኝቷል።",
            remedy_en="Prioritise this one for verification — visibility is running ahead of evidence.",
            remedy_am="ይህንን ለማረጋገጫ ቅድሚያ ይስጡ — ተደራሽነቱ ከማስረጃው እየቀደመ ነው።",
        ),
        Rule(
            id="risk.registration_missing",
            group="Legality",
            severity=Severity.WARN,
            test=lambda f: str(f.get("legal_form") or "") != "not_registered",
            pass_en="Company reports a registered legal form.",
            pass_am="ኩባንያው የተመዘገበ ሕጋዊ ቅርጽ አለው።",
            fail_en="Company reports that it is not yet registered.",
            fail_am="ኩባንያው ገና አለመመዝገቡን ገልጿል።",
            remedy_en="An unregistered company can be listed but can never run a campaign or receive funds.",
            remedy_am="ያልተመዘገበ ኩባንያ መዘርዘር ይችላል፤ ነገር ግን ዘመቻ ማካሄድም ሆነ ገንዘብ መቀበል አይችልም።",
        ),
        Rule(
            id="risk.stale_verification",
            group="Evidence",
            severity=Severity.WARN,
            test=lambda f: int(f.get("verification_age_days") or 0) <= 365,
            pass_en="Verification is current.",
            pass_am="ማረጋገጫው ወቅታዊ ነው።",
            fail_en="Verification is more than a year old.",
            fail_am="ማረጋገጫው ከአንድ ዓመት በላይ አስቆጥሯል።",
            remedy_en="Re-check the licence — Ethiopian trade licences renew annually.",
            remedy_am="ፈቃዱን እንደገና ያረጋግጡ — የኢትዮጵያ የንግድ ፈቃዶች በየዓመቱ ይታደሳሉ።",
        ),
        Rule(
            id="risk.payout_name_mismatch",
            group="Payout",
            severity=Severity.WARN,
            test=lambda f: bool(f.get("payout_name_matches_company", True)),
            pass_en="Payout account name matches the company name.",
            pass_am="የክፍያ ሒሳቡ ስም ከኩባንያው ስም ጋር ይመሳሰላል።",
            fail_en="Payout account name does not match the company name.",
            fail_am="የክፍያ ሒሳቡ ስም ከኩባንያው ስም ጋር አይመሳሰልም።",
            remedy_en="Confirm the account belongs to the company before approving any payout.",
            remedy_am="ማንኛውንም ክፍያ ከማጽደቅዎ በፊት ሒሳቡ የኩባንያው መሆኑን ያረጋግጡ።",
        ),
    ),
)


ALL_RULESETS: tuple[RuleSet, ...] = (
    READINESS, PUBLICATION, INTRODUCTION, CAMPAIGN, NEED, RISK
)

RULESETS_BY_NAME: dict[str, RuleSet] = {ruleset.name: ruleset for ruleset in ALL_RULESETS}


def get_ruleset(name: str) -> RuleSet:
    try:
        return RULESETS_BY_NAME[name]
    except KeyError:
        available = ", ".join(sorted(RULESETS_BY_NAME))
        raise KeyError(f"Unknown ruleset {name!r}. Available: {available}") from None
