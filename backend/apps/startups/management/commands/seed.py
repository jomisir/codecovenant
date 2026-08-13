"""
Seed the demo.

Not fixtures — this builds the world the pitch walks through: the companies from
the primary research, an investor who behaves like the one who was interviewed,
a moderator with a real queue, and a live campaign with money in it.

Completeness is varied on purpose. Two profiles sit near the top, two around
halfway, one deliberately below thirty, so the readiness ring visibly does
something the moment the discovery page loads and the gaps render in --cherry.

    python manage.py seed              # idempotent, safe to re-run
    python manage.py seed --flush      # wipe demo data first
"""

from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ConsentPurpose, ConsentRecord
from apps.accounts.roles import Role
from apps.campaigns.models import (
    Campaign,
    CampaignReward,
    CampaignStatus,
    FundingModel,
)
from apps.catalog.models import Region, Sector
from apps.disclosure.models import DisclosureField, DisclosureGroup, DisclosureValue, FieldType
from apps.intros.models import IntroRequest, IntroRequestEvent, IntroStatus
from apps.investors.models import InvestorProfile, InvestorType, WatchlistItem
from apps.moderation.models import (
    ReviewQueueItem,
    SubjectType,
    Verification,
    VerificationMethod,
    VerificationStatus,
)
from apps.payments.services import settle_contribution, start_contribution
from apps.scoring.services import rescore_all
from apps.security.models import ConsoleIPRule
from apps.signals.models import Signal
from apps.startups.models import (
    Document,
    DocumentType,
    LegalForm,
    PublicationStatus,
    Stage,
    Startup,
    TeamMember,
)
from apps.tenancy.models import Tenant, TenantMembership, TenantRole, TenantType

User = get_user_model()
DEMO_PASSWORD = "JebenaDemo2026!"

SECTORS = [
    ("fintech", "Fintech", "ፊንቴክ"),
    ("agritech", "Agritech", "አግሪቴክ"),
    ("logistics", "Logistics", "ሎጂስቲክስ"),
    ("health", "Health", "ጤና"),
    ("education", "Education", "ትምህርት"),
    ("manufacturing", "Manufacturing", "ማኑፋክቸሪንግ"),
    ("retail", "Retail", "ችርቻሮ"),
    ("ict-services", "ICT services", "የአይሲቲ አገልግሎቶች"),
    ("tourism", "Tourism", "ቱሪዝም"),
    ("energy", "Energy", "ኃይል"),
]

REGIONS = [
    ("addis-ababa", "Addis Ababa", "አዲስ አበባ", None),
    ("bole", "Bole", "ቦሌ", "addis-ababa"),
    ("kirkos", "Kirkos", "ቂርቆስ", "addis-ababa"),
    ("yeka", "Yeka", "የካ", "addis-ababa"),
    ("nifas-silk-lafto", "Nifas Silk-Lafto", "ንፋስ ስልክ ላፍቶ", "addis-ababa"),
    ("addis-ketema", "Addis Ketema", "አዲስ ከተማ", "addis-ababa"),
    ("lideta", "Lideta", "ልደታ", "addis-ababa"),
    ("gullele", "Gullele", "ጉለሌ", "addis-ababa"),
    ("akaky-kaliti", "Akaky Kaliti", "አቃቂ ቃሊቲ", "addis-ababa"),
    ("oromia", "Oromia", "ኦሮሚያ", None),
    ("amhara", "Amhara", "አማራ", None),
    ("tigray", "Tigray", "ትግራይ", None),
    ("sidama", "Sidama", "ሲዳማ", None),
    ("dire-dawa", "Dire Dawa", "ድሬዳዋ", None),
    ("hawassa", "Hawassa", "ሀዋሳ", "sidama"),
]

# The standardised questionnaire. Every startup answers exactly these, which is
# what makes two profiles comparable.
DISCLOSURE_FIELDS = [
    dict(
        key="legal_form", group=DisclosureGroup.IDENTITY, field_type=FieldType.ENUM,
        label_en="Legal form", label_am="ሕጋዊ ቅርጽ", weight=8, is_required=True, display_order=10,
        help_en="How the company is registered.", help_am="ኩባንያው የተመዘገበበት መንገድ።",
        unlocks_en="Investors filter out unregistered companies by default.",
        unlocks_am="ባለሀብቶች ያልተመዘገቡ ኩባንያዎችን በነባሪ ያገላሉ።",
        enum_options=[
            {"value": "sole_proprietorship", "label_en": "Sole proprietorship", "label_am": "የግል ንብረት"},
            {"value": "plc", "label_en": "Private limited company (PLC)", "label_am": "ኃላፊነቱ የተወሰነ የግል ማህበር"},
            {"value": "share_company", "label_en": "Share company", "label_am": "አክሲዮን ማህበር"},
            {"value": "cooperative", "label_en": "Cooperative", "label_am": "ኅብረት ሥራ ማህበር"},
            {"value": "not_registered", "label_en": "Not yet registered", "label_am": "ገና አልተመዘገበም"},
        ],
    ),
    dict(
        key="registration_status", group=DisclosureGroup.IDENTITY, field_type=FieldType.ENUM,
        label_en="Trade licence status", label_am="የንግድ ፈቃድ ሁኔታ", weight=6, is_required=True,
        display_order=20,
        help_en="Current status of your Ministry of Trade licence.",
        help_am="የንግድ ሚኒስቴር ፈቃድዎ ወቅታዊ ሁኔታ።",
        unlocks_en="Required before a crowdfunding campaign can open.",
        unlocks_am="የገንዘብ ማሰባሰብ ዘመቻ ከመክፈትዎ በፊት ያስፈልጋል።",
        enum_options=[
            {"value": "current", "label_en": "Current", "label_am": "ወቅታዊ"},
            {"value": "renewing", "label_en": "Renewal in progress", "label_am": "በመታደስ ላይ"},
            {"value": "applied", "label_en": "Applied, awaiting issue", "label_am": "አመልክቷል፣ በመጠባበቅ ላይ"},
            {"value": "none", "label_en": "None", "label_am": "የለም"},
        ],
    ),
    dict(
        key="licences_held", group=DisclosureGroup.IDENTITY, field_type=FieldType.TEXT,
        label_en="Sectoral licences held", label_am="የተያዙ የዘርፍ ፈቃዶች", weight=5, display_order=30,
        help_en="Any regulator licences you already hold.", help_am="አስቀድመው የያዟቸው የተቆጣጣሪ ፈቃዶች።",
    ),
    dict(
        key="licences_pending", group=DisclosureGroup.IDENTITY, field_type=FieldType.TEXT,
        label_en="Licences pending", label_am="በመጠባበቅ ላይ ያሉ ፈቃዶች", weight=4, display_order=40,
        help_en="Licences you have applied for and are waiting on.",
        help_am="አመልክተው በመጠባበቅ ላይ ያሉ ፈቃዶች።",
    ),
    dict(
        key="revenue_band", group=DisclosureGroup.FINANCIAL, field_type=FieldType.ENUM,
        label_en="Monthly revenue", label_am="ወርሃዊ ገቢ", weight=10, is_required=True,
        display_order=50,
        help_en="A band, not an exact figure.", help_am="ክልል እንጂ ትክክለኛ አኃዝ አይደለም።",
        unlocks_en="The most-used filter on the investor side.",
        unlocks_am="በባለሀብቶች በኩል በብዛት የሚሠራበት ማጣሪያ።",
        enum_options=[
            {"value": "none", "label_en": "No revenue yet", "label_am": "ገና ገቢ የለም"},
            {"value": "under_50k", "label_en": "Under 50,000 ETB", "label_am": "ከ50,000 ብር በታች"},
            {"value": "50k_250k", "label_en": "50,000 – 250,000 ETB", "label_am": "50,000 – 250,000 ብር"},
            {"value": "250k_1m", "label_en": "250,000 – 1,000,000 ETB", "label_am": "250,000 – 1,000,000 ብር"},
            {"value": "over_1m", "label_en": "Over 1,000,000 ETB", "label_am": "ከ1,000,000 ብር በላይ"},
        ],
    ),
    dict(
        key="profitability", group=DisclosureGroup.FINANCIAL, field_type=FieldType.ENUM,
        label_en="Profitability", label_am="ትርፋማነት", weight=5, display_order=60,
        enum_options=[
            {"value": "profitable", "label_en": "Profitable", "label_am": "ትርፋማ"},
            {"value": "breakeven", "label_en": "Around break-even", "label_am": "በእኩል ደረጃ"},
            {"value": "loss", "label_en": "Operating at a loss", "label_am": "በኪሳራ ላይ"},
        ],
    ),
    dict(
        key="existing_investors", group=DisclosureGroup.FINANCIAL, field_type=FieldType.TEXT,
        label_en="Existing investors", label_am="አሁን ያሉ ባለሀብቶች", weight=5, display_order=70,
        help_en="Who has already put money in. Write 'None' if nobody has.",
        help_am="እስካሁን ገንዘብ ያፈሰሰው ማን ነው። ማንም ከሌለ 'የለም' ይጻፉ።",
    ),
    dict(
        key="customer_band", group=DisclosureGroup.TRACTION, field_type=FieldType.ENUM,
        label_en="Customers", label_am="ደንበኞች", weight=7, is_required=True, display_order=80,
        enum_options=[
            {"value": "none", "label_en": "None yet", "label_am": "ገና የለም"},
            {"value": "1_10", "label_en": "1 – 10", "label_am": "1 – 10"},
            {"value": "11_100", "label_en": "11 – 100", "label_am": "11 – 100"},
            {"value": "101_1000", "label_en": "101 – 1,000", "label_am": "101 – 1,000"},
            {"value": "over_1000", "label_en": "Over 1,000", "label_am": "ከ1,000 በላይ"},
        ],
    ),
    dict(
        key="growth_trend", group=DisclosureGroup.TRACTION, field_type=FieldType.ENUM,
        label_en="Growth trend", label_am="የዕድገት አዝማሚያ", weight=5, display_order=90,
        enum_options=[
            {"value": "rapid", "label_en": "Growing quickly", "label_am": "በፍጥነት እያደገ"},
            {"value": "growing", "label_en": "Growing", "label_am": "እያደገ"},
            {"value": "flat", "label_en": "Flat", "label_am": "በተመሳሳይ ደረጃ"},
            {"value": "declining", "label_en": "Declining", "label_am": "እየቀነሰ"},
        ],
    ),
    dict(
        key="key_milestone", group=DisclosureGroup.TRACTION, field_type=FieldType.LONG_TEXT,
        label_en="Key milestone", label_am="ዋና ስኬት", weight=8, display_order=100,
        help_en="One concrete thing you achieved, and when.", help_am="ያሳኩት አንድ ተጨባጭ ነገር እና መቼ እንደሆነ።",
    ),
    dict(
        key="founders_full_time", group=DisclosureGroup.TEAM, field_type=FieldType.NUMBER,
        label_en="Founders working full time", label_am="ሙሉ ጊዜ የሚሠሩ መስራቾች", weight=5,
        display_order=110,
    ),
    dict(
        key="jobs_created", group=DisclosureGroup.TEAM, field_type=FieldType.NUMBER,
        label_en="Local jobs created", label_am="የተፈጠሩ የአካባቢ የሥራ ዕድሎች", weight=6, display_order=120,
        help_en="People you employ in Ethiopia, full or part time.",
        help_am="በኢትዮጵያ ውስጥ የቀጠሯቸው ሰዎች፣ በሙሉ ወይም በትርፍ ጊዜ።",
        unlocks_en="Raises your position in the community campaign feed.",
        unlocks_am="በማህበረሰብ ዘመቻ ዝርዝር ውስጥ ያለዎትን ደረጃ ከፍ ያደርጋል።",
    ),
    dict(
        key="instrument", group=DisclosureGroup.ASK, field_type=FieldType.ENUM,
        label_en="Instrument sought", label_am="የሚፈለገው የመዋዕለ ንዋይ ዓይነት", weight=5, display_order=130,
        help_en="What you are offering an investor. Negotiated off the platform.",
        help_am="ለባለሀብት የሚያቀርቡት። ድርድሩ ከመድረኩ ውጪ ይካሄዳል።",
        enum_options=[
            {"value": "equity", "label_en": "Equity", "label_am": "አክሲዮን"},
            {"value": "convertible", "label_en": "Convertible", "label_am": "ተለዋዋጭ"},
            {"value": "revenue_share", "label_en": "Revenue share", "label_am": "የገቢ ድርሻ"},
            {"value": "loan", "label_en": "Loan", "label_am": "ብድር"},
        ],
    ),
    dict(
        key="equity_offered_range", group=DisclosureGroup.ASK, field_type=FieldType.TEXT,
        label_en="Equity offered", label_am="የሚቀርብ የአክሲዮን ድርሻ", weight=4, display_order=140,
        help_en="A range, for example 10–15%.", help_am="ክልል፣ ለምሳሌ 10–15%።",
    ),
    dict(
        key="declared_risks", group=DisclosureGroup.RISK, field_type=FieldType.LONG_TEXT,
        label_en="Risks you see", label_am="የሚያዩዋቸው ስጋቶች", weight=8, is_required=True,
        display_order=150,
        help_en="Say the honest ones. Investors read a blank here as the biggest risk of all.",
        help_am="እውነተኞቹን ይናገሩ። ባለሀብቶች እዚህ ባዶ ማየትን ከሁሉ የከፋ ስጋት አድርገው ይቆጥሩታል።",
    ),
    dict(
        key="import_substitution", group=DisclosureGroup.RISK, field_type=FieldType.BOOLEAN,
        label_en="Replaces imported goods", label_am="ከውጭ የሚገባ ምርት ይተካል", weight=4, display_order=160,
        unlocks_en="Raises your position in the community campaign feed.",
        unlocks_am="በማህበረሰብ ዘመቻ ዝርዝር ውስጥ ያለዎትን ደረጃ ከፍ ያደርጋል።",
    ),
    dict(
        key="women_led", group=DisclosureGroup.TEAM, field_type=FieldType.BOOLEAN,
        label_en="Women-led", label_am="በሴት የሚመራ", weight=3, display_order=170,
    ),
    dict(
        key="youth_led", group=DisclosureGroup.TEAM, field_type=FieldType.BOOLEAN,
        label_en="Youth-led (under 35)", label_am="በወጣት የሚመራ (ከ35 ዓመት በታች)", weight=3,
        display_order=180,
    ),
]

# Primary-research companies first, then realistic Addis startups.
# `fill` is the fraction of optional disclosure answered, which is how the demo
# gets a visible spread of readiness rings.
COMPANIES = [
    dict(
        slug="medhanit", name_en="Medhanit", name_am="መድኃኒት",
        tagline_en="Pharmacy stock visibility for Addis neighbourhood chemists.",
        tagline_am="ለአዲስ አበባ የአካባቢ ፋርማሲዎች የመድኃኒት ክምችት ግልጽነት።",
        founder=("Bamlak Alemayehu", "bamlak@medhanit.example.et"),
        sector="health", stage=Stage.EARLY_REVENUE, region="kirkos", founded_year=2022,
        team_size=11, legal_form=LegalForm.PLC, capital=Decimal("3500000.00"),
        fill=1.0, verified=True, published=True, research=True,
        use_of_funds=(
            "Two thirds goes to working capital so we can hold stock for the 40 "
            "pharmacies already on the platform without them prepaying. The rest "
            "covers two field staff in Kirkos and Lideta and twelve months of "
            "server and SMS costs."
        ),
        risks=(
            "Our margin depends on wholesaler credit terms, and those tightened "
            "twice last year. If a large importer moves to cash-only we lose "
            "roughly a month of runway. Second risk is regulatory: pharmacy stock "
            "data is not currently regulated, but we assume it will be."
        ),
        milestone=(
            "Reached 40 paying pharmacies across Kirkos and Lideta in March 2026, "
            "up from 9 the previous September, with no paid marketing."
        ),
    ),
    dict(
        slug="nisir-electromechanical",
        name_en="Nisir Electromechanical Industries and Trading PLC",
        name_am="ንስር ኤሌክትሮሜካኒካል ኢንዱስትሪዎችና ንግድ ኃ.የተ.የግ.ማ.",
        tagline_en="Locally manufactured electromechanical components, replacing imports.",
        tagline_am="ከውጭ የሚገቡ ምርቶችን የሚተኩ በአገር ውስጥ የሚመረቱ ኤሌክትሮሜካኒካል ክፍሎች።",
        founder=("Thewodros Hailemariam", "thewodros@nisir.example.et"),
        sector="manufacturing", stage=Stage.GROWTH, region="akaky-kaliti", founded_year=2019,
        team_size=34, legal_form=LegalForm.PLC, capital=Decimal("4000000.00"),
        fill=0.95, verified=True, published=True, research=True,
        use_of_funds=(
            "A second CNC line at Akaky, raising output from 600 to 1,600 units a "
            "month, plus the raw-material buffer that line needs. Import lead "
            "times run 90 to 120 days, so the buffer is the difference between "
            "quoting a customer four weeks and quoting them four months."
        ),
        risks=(
            "Foreign exchange availability is the binding constraint on every "
            "input we cannot source locally. Licensing for the expanded facility "
            "took eleven months last time and we have budgeted for the same again."
        ),
        milestone=(
            "Displaced an imported component line for two state utilities in 2025, "
            "delivering 7,200 units against a 12-month contract with no rejections."
        ),
    ),
    dict(
        slug="megaleio-trading", name_en="Megaleio Trading PLC", name_am="መጋሌዮ ትሬዲንግ ኃ.የተ.የግ.ማ.",
        tagline_en="Merkato wholesale trading, moving to structured retail distribution.",
        tagline_am="የመርካቶ የጅምላ ንግድ፣ ወደ የተደራጀ የችርቻሮ ስርጭት እየተሸጋገረ።",
        founder=("Meba Matios", "meba@megaleio.example.et"),
        sector="retail", stage=Stage.EARLY_REVENUE, region="addis-ketema", founded_year=2020,
        team_size=18, legal_form=LegalForm.PLC, capital=Decimal("2500000.00"),
        fill=0.55, verified=True, published=True, research=True,
        use_of_funds=(
            "Warehouse lease in Addis Ketema and a delivery vehicle. We currently "
            "rent space by the week, which costs about 30% more annualised."
        ),
        risks="Supply is unreliable and prices move weekly.",
        milestone="Supplying 60 retailers across Merkato as of early 2026.",
    ),
    dict(
        # The PRD names three of five interview subjects. These two carry the
        # remaining interviews — rename them once the team confirms consent to
        # be named, and update research_note accordingly.
        slug="tikur-abay-logistics", name_en="Tikur Abay Logistics", name_am="ጥቁር አባይ ሎጂስቲክስ",
        tagline_en="Cold-chain delivery between Oromia farms and Addis buyers.",
        tagline_am="ከኦሮሚያ እርሻዎች ወደ አዲስ አበባ ገዢዎች የቀዝቃዛ ሰንሰለት አቅርቦት።",
        founder=("Selamawit Girma", "selamawit@tikurabay.example.et"),
        sector="logistics", stage=Stage.EARLY_REVENUE, region="oromia", founded_year=2021,
        team_size=22, legal_form=LegalForm.PLC, capital=Decimal("1800000.00"),
        fill=0.85, verified=True, published=True, research=True,
        use_of_funds=(
            "Two refrigerated vehicles and a solar cold room at the Sululta "
            "collection point. Post-harvest loss on our current route runs at 22%; "
            "the cold room takes it under 8% on the same volume."
        ),
        risks=(
            "Fuel price volatility and road closures on the Sululta corridor. We "
            "hold two weeks of fuel but nothing beyond that."
        ),
        milestone=(
            "Cut spoilage from 31% to 22% on the Sululta–Addis route in eight "
            "months by changing collection timing alone, before any new equipment."
        ),
    ),
    dict(
        slug="berhan-solar", name_en="Berhan Solar", name_am="ብርሃን ሶላር",
        tagline_en="Pay-as-you-go solar home systems for off-grid Amhara households.",
        tagline_am="ከኤሌክትሪክ መስመር ውጪ ላሉ የአማራ ቤተሰቦች በክፍያ የሚሠራ የፀሐይ ኃይል ሥርዓት።",
        founder=("Dawit Nega", "dawit@berhansolar.example.et"),
        sector="energy", stage=Stage.EARLY_REVENUE, region="amhara", founded_year=2022,
        team_size=15, legal_form=LegalForm.PLC, capital=Decimal("2200000.00"),
        fill=0.8, verified=True, published=True, research=True,
        use_of_funds=(
            "Inventory for 400 additional home systems and the field agent network "
            "to install and service them across three woredas."
        ),
        risks=(
            "Customer repayment over 18 months is our whole model, and we have "
            "only 14 months of repayment history to price it on."
        ),
        milestone="1,100 systems installed across three woredas by February 2026.",
    ),
    dict(
        slug="addis-agri-link", name_en="Addis Agri Link", name_am="አዲስ አግሪ ሊንክ",
        tagline_en="Direct sourcing between smallholder co-ops and Addis restaurants.",
        tagline_am="በአነስተኛ አርሶ አደር ማህበራትና በአዲስ አበባ ምግብ ቤቶች መካከል ቀጥተኛ ግዢ።",
        founder=("Hana Tesfaye", "hana@addisagri.example.et"),
        sector="agritech", stage=Stage.PROTOTYPE, region="bole", founded_year=2024,
        team_size=6, legal_form=LegalForm.PLC, capital=Decimal("900000.00"),
        fill=0.5, verified=False, published=True,
        use_of_funds="Product build and two months of co-op onboarding.",
        risks="We have not tested whether restaurants will switch supplier for price alone.",
        milestone="Pilot with four restaurants in Bole running since January 2026.",
    ),
    dict(
        slug="qene-learning", name_en="Qene Learning", name_am="ቅኔ ትምህርት",
        tagline_en="Grade 9–12 exam preparation in Amharic and Afaan Oromo.",
        tagline_am="ከ9ኛ እስከ 12ኛ ክፍል በአማርኛና በአፋን ኦሮሞ የፈተና ዝግጅት።",
        founder=("Yohannes Bekele", "yohannes@qene.example.et"),
        sector="education", stage=Stage.EARLY_REVENUE, region="yeka", founded_year=2023,
        team_size=9, legal_form=LegalForm.PLC, capital=Decimal("1200000.00"),
        fill=0.65, verified=True, published=True,
        use_of_funds="Content production for the Afaan Oromo track and school partnerships.",
        risks="Seasonal revenue — almost everything lands in the two months before exams.",
        milestone="14,000 registered students, 2,100 of them paying, in the 2025 exam season.",
    ),
    dict(
        slug="shega-pay", name_en="Shega Pay", name_am="ሸጋ ፔይ",
        tagline_en="Merchant payment reconciliation for small Addis retailers.",
        tagline_am="ለአነስተኛ የአዲስ አበባ ነጋዴዎች የክፍያ ማስታረቅ አገልግሎት።",
        founder=("Kalkidan Assefa", "kalkidan@shegapay.example.et"),
        sector="fintech", stage=Stage.PROTOTYPE, region="lideta", founded_year=2025,
        team_size=4, legal_form=LegalForm.PLC, capital=Decimal("1500000.00"),
        fill=0.28, verified=False, published=True,
        use_of_funds="Engineering.",
        risks="",
        milestone="",
    ),
    dict(
        slug="gojo-stays", name_en="Gojo Stays", name_am="ጎጆ ስቴይስ",
        tagline_en="Verified short-stay listings for domestic and diaspora travellers.",
        tagline_am="ለአገር ውስጥና ለዲያስፖራ ተጓዦች የተረጋገጡ የአጭር ጊዜ መኖሪያዎች።",
        founder=("Rediet Mulugeta", "rediet@gojostays.example.et"),
        sector="tourism", stage=Stage.PROTOTYPE, region="nifas-silk-lafto", founded_year=2024,
        team_size=5, legal_form=LegalForm.SOLE, capital=Decimal("700000.00"),
        fill=0.45, verified=False, published=True,
        use_of_funds="Host verification process and a booking system.",
        risks="Trust on both sides is unproven and we have no deposit mechanism.",
        milestone="60 verified hosts across Addis.",
    ),
    dict(
        slug="tena-connect", name_en="Tena Connect", name_am="ጤና ኮኔክት",
        tagline_en="Teleconsultation linking Hawassa clinics to Addis specialists.",
        tagline_am="የሀዋሳ ክሊኒኮችን ከአዲስ አበባ ስፔሻሊስቶች ጋር የሚያገናኝ የርቀት ምክር።",
        founder=("Abel Girmay", "abel@tenaconnect.example.et"),
        sector="health", stage=Stage.IDEA, region="hawassa", founded_year=2025,
        team_size=3, legal_form=LegalForm.NOT_REGISTERED, capital=Decimal("600000.00"),
        fill=0.35, verified=False, published=False,
        use_of_funds="Registration, and a pilot with two clinics.",
        risks="We are not registered yet and cannot invoice.",
        milestone="",
    ),
    dict(
        slug="bete-build", name_en="Bete Build", name_am="ቤቴ ቢልድ",
        tagline_en="Compressed earth blocks for low-cost housing in Dire Dawa.",
        tagline_am="በድሬዳዋ ለዝቅተኛ ወጪ መኖሪያ ቤቶች የሚሆኑ የተጨመቁ የአፈር ብሎኮች።",
        founder=("Nardos Haile", "nardos@betebuild.example.et"),
        sector="manufacturing", stage=Stage.EARLY_REVENUE, region="dire-dawa", founded_year=2023,
        team_size=26, legal_form=LegalForm.PLC, capital=Decimal("2800000.00"),
        fill=0.75, verified=True, published=True,
        use_of_funds=(
            "A second block press and a curing yard, taking capacity from 1,200 to "
            "3,000 blocks a day, plus six additional local staff."
        ),
        risks="Cement price swings affect the stabiliser mix and our costing lags them by a month.",
        milestone="Supplied 180,000 blocks to two housing co-operatives in 2025.",
    ),
]

DISCLOSURE_ANSWERS = {
    "medhanit": {
        "legal_form": "plc", "registration_status": "current",
        "licences_held": "Trade licence; EFDA pharmacy distribution permit",
        "licences_pending": "None", "revenue_band": "250k_1m", "profitability": "breakeven",
        "existing_investors": "Two angel investors, family and friends round in 2023",
        "customer_band": "11_100", "growth_trend": "growing", "founders_full_time": 2,
        "jobs_created": 11, "instrument": "equity", "equity_offered_range": "12–18%",
        "import_substitution": False, "women_led": False, "youth_led": True,
    },
    "nisir-electromechanical": {
        "legal_form": "plc", "registration_status": "current",
        "licences_held": "Trade licence; manufacturing investment permit",
        "licences_pending": "Expanded facility environmental clearance",
        "revenue_band": "over_1m", "profitability": "profitable",
        "existing_investors": "Founder capital and a bank facility with Awash Bank",
        "customer_band": "11_100", "growth_trend": "growing", "founders_full_time": 3,
        "jobs_created": 34, "instrument": "equity", "equity_offered_range": "8–12%",
        "import_substitution": True, "women_led": False, "youth_led": False,
    },
    "megaleio-trading": {
        "legal_form": "plc", "registration_status": "current", "revenue_band": "250k_1m",
        "customer_band": "11_100", "jobs_created": 18, "declared_risks": None,
        "women_led": False,
    },
    "tikur-abay-logistics": {
        "legal_form": "plc", "registration_status": "current",
        "licences_held": "Trade licence; freight transport permit",
        "revenue_band": "250k_1m", "profitability": "breakeven",
        # No customer band on purpose: a visible gap on an otherwise strong
        # profile, so the demo has a company whose ring is high but not full.
        "existing_investors": "None", "growth_trend": "growing",
        "founders_full_time": 2, "jobs_created": 22, "instrument": "equity",
        "equity_offered_range": "15–20%", "import_substitution": False,
        "women_led": True, "youth_led": True,
    },
    "berhan-solar": {
        "legal_form": "plc", "registration_status": "current",
        "licences_held": "Trade licence; off-grid energy distribution permit",
        "revenue_band": "250k_1m", "profitability": "loss", "existing_investors": "One angel investor",
        "customer_band": "over_1000", "growth_trend": "rapid", "founders_full_time": 2,
        "jobs_created": 15, "instrument": "convertible", "import_substitution": True,
        "women_led": False, "youth_led": True,
    },
    "addis-agri-link": {
        "legal_form": "plc", "registration_status": "applied", "revenue_band": "under_50k",
        "customer_band": "1_10", "growth_trend": "growing", "jobs_created": 6,
        "women_led": True, "youth_led": True,
    },
    "qene-learning": {
        "legal_form": "plc", "registration_status": "current", "revenue_band": "50k_250k",
        "profitability": "loss", "customer_band": "over_1000", "growth_trend": "growing",
        "founders_full_time": 2, "jobs_created": 9, "instrument": "equity",
        "youth_led": True, "women_led": False,
    },
    "shega-pay": {
        "legal_form": "plc", "registration_status": "applied", "customer_band": "none",
        "youth_led": True,
    },
    "gojo-stays": {
        "legal_form": "sole_proprietorship", "registration_status": "current",
        "revenue_band": "under_50k", "customer_band": "11_100", "jobs_created": 5,
        "women_led": True, "youth_led": True,
    },
    "tena-connect": {
        "legal_form": "not_registered", "registration_status": "none", "revenue_band": "none",
        "customer_band": "none", "youth_led": True,
    },
    "bete-build": {
        "legal_form": "plc", "registration_status": "current",
        "licences_held": "Trade licence; construction materials permit",
        "revenue_band": "250k_1m", "profitability": "breakeven", "existing_investors": "None",
        "customer_band": "1_10", "founders_full_time": 2,
        "jobs_created": 26, "instrument": "equity", "equity_offered_range": "10–15%",
        "import_substitution": True, "women_led": True, "youth_led": False,
    },
}

# Which documents each company has uploaded, and which of those a reviewer has
# actually verified. Set explicitly per company rather than derived from a
# single "completeness" number, because the interesting states are the mixed
# ones: uploaded but unverified, verified licence but no financials, nothing at
# all. This is what gives the readiness ring a visible spread across the feed
# and puts real gaps in --cherry on at least two profiles.
L, T, F, P = (
    DocumentType.BUSINESS_LICENCE,
    DocumentType.TIN_CERTIFICATE,
    DocumentType.FINANCIAL_SUMMARY,
    DocumentType.PITCH_DECK,
)
DOC_PLAN = {
    "nisir-electromechanical": {"docs": [L, T, F, P], "verified": [L, T, F]},
    "medhanit": {"docs": [L, T, F, P], "verified": [L, T]},
    "berhan-solar": {"docs": [L, T], "verified": [L, T]},
    "tikur-abay-logistics": {"docs": [L, T, F], "verified": [L]},
    "bete-build": {"docs": [L, F], "verified": [L]},
    "qene-learning": {"docs": [L], "verified": []},
    # Megaleio is the "documents on file, nobody has checked them" case — the
    # exact state the readiness score is meant to price differently from
    # verified evidence.
    "megaleio-trading": {"docs": [L, T], "verified": []},
    "addis-agri-link": {"docs": [L], "verified": []},
    "gojo-stays": {"docs": [L], "verified": []},
    "shega-pay": {"docs": [L], "verified": []},
    "tena-connect": {"docs": [], "verified": []},
}

INVESTORS = [
    dict(
        email="thewodros.investor@nisir.example.et", name="Thewodros Hailemariam",
        display="Thewodros Hailemariam", investor_type=InvestorType.ANGEL,
        org="Nisir Electromechanical", accredited=True, verified=True,
        bio=(
            "Manufacturer and angel investor in Addis. Backs companies where I "
            "can read the operations, and I ask for less equity when the numbers "
            "are already on the table."
        ),
        sectors=["manufacturing", "logistics", "energy"], ticket=(500000, 3000000),
    ),
    dict(
        email="hiwot@diasporafund.example", name="Hiwot Abera", display="Hiwot Abera",
        investor_type=InvestorType.DIASPORA, org="Sheba Diaspora Syndicate",
        accredited=True, verified=True,
        bio="Diaspora investor based in Washington DC, investing in Ethiopian health and education.",
        sectors=["health", "education", "fintech"], ticket=(250000, 1500000),
    ),
    dict(
        email="samuel@rift.example.et", name="Samuel Desta", display="Rift Valley Capital",
        investor_type=InvestorType.INSTITUTIONAL, org="Rift Valley Capital",
        accredited=False, verified=False,
        bio="Early-stage fund looking at agritech and logistics across the Rift Valley corridor.",
        sectors=["agritech", "logistics"], ticket=(1000000, 6000000),
    ),
]


class Command(BaseCommand):
    help = "Seed Jebena Link with the demo world from the primary research."

    def add_arguments(self, parser):
        parser.add_argument("--flush", action="store_true", help="delete demo data first")
        parser.add_argument("--no-money", action="store_true", help="skip the campaign and contributions")

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(1321)  # deterministic demo, named for Proclamation 1321/2024

        if options["flush"]:
            self._flush()

        self.stdout.write(self.style.MIGRATE_HEADING("Reference data"))
        sectors = self._seed_sectors()
        regions = self._seed_regions()
        self._seed_disclosure_fields()
        self._seed_console_allowlist()

        self.stdout.write(self.style.MIGRATE_HEADING("People"))
        console = self._seed_console_users()
        investors = self._seed_investors(sectors)

        self.stdout.write(self.style.MIGRATE_HEADING("Companies"))
        startups = self._seed_startups(sectors, regions, console["moderator"])

        self.stdout.write(self.style.MIGRATE_HEADING("Activity"))
        self._seed_signals_and_watchlists(startups, investors)
        self._seed_intros(startups, investors)

        if not options["no_money"]:
            self.stdout.write(self.style.MIGRATE_HEADING("Community campaign"))
            self._seed_campaign(startups, investors, console["admin"])

        self.stdout.write(self.style.MIGRATE_HEADING("Scoring"))
        result = rescore_all()
        self.stdout.write(
            f"  scored {result['startups']} startups, {result['campaigns']} campaigns"
        )

        self._report(startups)

    # -- flush --------------------------------------------------------------
    def _flush(self):
        self.stdout.write(self.style.WARNING("Flushing demo data…"))
        from apps.campaigns.models import CampaignLedgerEntry, Contribution, Disbursement
        from apps.security.models import AuditLog

        # Ledger and audit rows are protected by database triggers, so they are
        # removed with a direct TRUNCATE that disables the trigger for the
        # duration. This is the only place that is ever acceptable, and it only
        # runs behind an explicit --flush on a demo database.
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("ALTER TABLE campaigns_ledger_entry DISABLE TRIGGER USER;")
            cursor.execute("TRUNCATE campaigns_ledger_entry CASCADE;")
            cursor.execute("ALTER TABLE campaigns_ledger_entry ENABLE TRIGGER USER;")
            cursor.execute("ALTER TABLE security_audit_log DISABLE TRIGGER USER;")
            cursor.execute("TRUNCATE security_audit_log CASCADE;")
            cursor.execute("ALTER TABLE security_audit_log ENABLE TRIGGER USER;")

        Disbursement.objects.all().delete()
        Contribution.objects.all().delete()
        Campaign.objects.all().delete()
        IntroRequestEvent.objects.all().delete()
        IntroRequest.objects.all().delete()
        Signal.objects.all().delete()
        WatchlistItem.objects.all().delete()
        Verification.objects.all().delete()
        ReviewQueueItem.objects.all().delete()
        Document.objects.all().delete()
        TeamMember.objects.all().delete()
        DisclosureValue.objects.all().delete()
        Startup.objects.all().delete()
        InvestorProfile.objects.all().delete()
        TenantMembership.objects.all().delete()
        Tenant.objects.all().delete()
        User.objects.exclude(is_superuser=True).delete()

    # -- reference ----------------------------------------------------------
    def _seed_sectors(self) -> dict[str, Sector]:
        out = {}
        for order, (slug, name_en, name_am) in enumerate(SECTORS):
            sector, _ = Sector.objects.update_or_create(
                slug=slug,
                defaults={"name_en": name_en, "name_am": name_am, "display_order": order},
            )
            out[slug] = sector
        self.stdout.write(f"  {len(out)} sectors")
        return out

    def _seed_regions(self) -> dict[str, Region]:
        out: dict[str, Region] = {}
        for order, (slug, name_en, name_am, parent_slug) in enumerate(REGIONS):
            region, _ = Region.objects.update_or_create(
                slug=slug,
                defaults={
                    "name_en": name_en,
                    "name_am": name_am,
                    "display_order": order,
                    "is_sub_city": parent_slug is not None,
                    "parent": out.get(parent_slug) if parent_slug else None,
                },
            )
            out[slug] = region
        self.stdout.write(f"  {len(out)} regions and sub-cities")
        return out

    def _seed_disclosure_fields(self):
        for spec in DISCLOSURE_FIELDS:
            DisclosureField.objects.update_or_create(key=spec["key"], defaults=spec)
        self.stdout.write(f"  {len(DISCLOSURE_FIELDS)} disclosure fields")

    def _seed_console_allowlist(self):
        """
        Seed the console allowlist so the IP gate is genuinely enforcing.

        Loopback and the RFC1918 ranges are active, which covers local
        development and anything behind a private load balancer. The open
        0.0.0.0/0 entry is seeded INACTIVE — it exists as a documented escape
        hatch for a public demo, and turning it on is a deliberate act by a
        superadmin rather than an accident of configuration.
        """
        entries = [
            ("Loopback (local development)", "127.0.0.0/8", True),
            ("Private network 10/8", "10.0.0.0/8", True),
            ("Private network 172.16/12", "172.16.0.0/12", True),
            ("Private network 192.168/16", "192.168.0.0/16", True),
            ("Open access — activate only for a public demo", "0.0.0.0/0", False),
        ]
        for label, cidr, active in entries:
            ConsoleIPRule.objects.update_or_create(
                cidr=cidr,
                defaults={"label": label, "is_active": active, "roles": []},
            )
        self.stdout.write(f"  {len(entries)} console IP rules (1 inactive escape hatch)")

    # -- people -------------------------------------------------------------
    def _make_user(self, *, email, name, role, phone="") -> User:
        user, created = User.objects.get_or_create(
            email=email,
            defaults={"full_name": name, "role": role, "phone": phone},
        )
        if created:
            user.set_password(DEMO_PASSWORD)
            user.email_verified_at = timezone.now()
            user.onboarded_at = timezone.now()
            user.save()
            ConsentRecord.objects.create(
                user=user,
                purpose=ConsentPurpose.ACCOUNT,
                granted=True,
                granted_at=timezone.now(),
                policy_version=settings.JEBENA["POLICY_VERSION"],
            )
        return user

    def _seed_console_users(self) -> dict[str, User]:
        console = {
            "superadmin": self._make_user(
                email="superadmin@jebena.link", name="Joseph Tadesse Abzo",
                role=Role.SUPERADMIN,
            ),
            "admin": self._make_user(
                email="admin@jebena.link", name="Liya Getachew", role=Role.ADMIN
            ),
            "moderator": self._make_user(
                email="moderator@jebena.link", name="Fitsum Alemu", role=Role.MODERATOR
            ),
        }
        for user in console.values():
            if user.role == Role.SUPERADMIN:
                user.is_superuser = True
                user.save()
        self.stdout.write(f"  {len(console)} console accounts")
        return console

    def _seed_investors(self, sectors) -> list[InvestorProfile]:
        profiles = []
        for spec in INVESTORS:
            user = self._make_user(
                email=spec["email"], name=spec["name"], role=Role.INVESTOR
            )
            profile, _ = InvestorProfile.objects.update_or_create(
                user=user,
                defaults={
                    "display_name": spec["display"],
                    "investor_type": spec["investor_type"],
                    "organisation": spec["org"],
                    "bio_en": spec["bio"],
                    "typical_ticket_min_birr": Decimal(spec["ticket"][0]),
                    "typical_ticket_max_birr": Decimal(spec["ticket"][1]),
                    "is_verified": spec["verified"],
                    "verified_at": timezone.now() if spec["verified"] else None,
                    "accredited_attested_at": timezone.now() if spec["accredited"] else None,
                    "accreditation_statement": (
                        "Seeded demo attestation." if spec["accredited"] else ""
                    ),
                    "country": "US" if spec["investor_type"] == InvestorType.DIASPORA else "ET",
                },
            )
            profile.sectors_of_interest.set(
                [sectors[slug] for slug in spec["sectors"] if slug in sectors]
            )
            for purpose in (ConsentPurpose.CONTACT_SHARING, ConsentPurpose.COMMUNICATIONS):
                ConsentRecord.objects.get_or_create(
                    user=user,
                    purpose=purpose,
                    granted=True,
                    defaults={
                        "granted_at": timezone.now(),
                        "policy_version": settings.JEBENA["POLICY_VERSION"],
                    },
                )
            profiles.append(profile)
        self.stdout.write(f"  {len(profiles)} investor accounts")
        return profiles

    # -- companies ----------------------------------------------------------
    def _seed_startups(self, sectors, regions, moderator) -> dict[str, Startup]:
        out: dict[str, Startup] = {}
        for spec in COMPANIES:
            founder_name, founder_email = spec["founder"]
            founder = self._make_user(
                email=founder_email, name=founder_name, role=Role.STARTUP,
                phone=f"+2519{random.randint(10000000, 99999999)}",
            )
            tenant, _ = Tenant.objects.get_or_create(
                slug=spec["slug"],
                defaults={
                    "name": spec["name_en"],
                    "tenant_type": TenantType.STARTUP,
                    "contact_email": founder_email,
                    "contact_phone": founder.phone,
                    "created_by": founder,
                },
            )
            TenantMembership.objects.get_or_create(
                tenant=tenant, user=founder,
                defaults={"tenant_role": TenantRole.OWNER, "title": "Founder"},
            )
            for purpose in (ConsentPurpose.PROFILE_PUBLICATION, ConsentPurpose.CROWDFUNDING):
                ConsentRecord.objects.get_or_create(
                    user=founder, purpose=purpose, granted=True,
                    defaults={
                        "granted_at": timezone.now(),
                        "policy_version": settings.JEBENA["POLICY_VERSION"],
                    },
                )

            startup, _ = Startup.objects.update_or_create(
                slug=spec["slug"],
                defaults={
                    "tenant": tenant,
                    "name_en": spec["name_en"],
                    "name_am": spec["name_am"],
                    "tagline_en": spec["tagline_en"],
                    "tagline_am": spec["tagline_am"],
                    "sector": sectors.get(spec["sector"]),
                    "stage": spec["stage"],
                    "region": regions.get(spec["region"]),
                    "sub_city": regions[spec["region"]].name_en
                    if regions.get(spec["region"]) and regions[spec["region"]].is_sub_city
                    else "",
                    "founded_year": spec["founded_year"],
                    "team_size": spec["team_size"],
                    "legal_form": spec["legal_form"],
                    "licence_number": (
                        f"MoTRI/{random.randint(100000, 999999)}"
                        if spec["legal_form"] != LegalForm.NOT_REGISTERED
                        else ""
                    ),
                    "tin": (
                        str(random.randint(1000000000, 9999999999))
                        if spec["legal_form"] != LegalForm.NOT_REGISTERED
                        else ""
                    ),
                    "capital_sought_birr": spec["capital"],
                    "use_of_funds_en": spec["use_of_funds"],
                    "website": f"https://{spec['slug'].replace('-', '')}.example.et",
                    "status": (
                        PublicationStatus.PUBLISHED if spec["published"] else PublicationStatus.DRAFT
                    ),
                    "published_at": timezone.now() if spec["published"] else None,
                    "created_by": founder,
                },
            )
            self._seed_team(startup, founder_name, spec)
            self._seed_disclosure(startup, spec)
            self._seed_documents(startup, founder, moderator, spec)
            out[spec["slug"]] = startup

        self.stdout.write(f"  {len(out)} companies")
        return out

    def _seed_team(self, startup, founder_name, spec):
        TeamMember.objects.get_or_create(
            startup=startup, full_name=founder_name,
            defaults={
                "role_title": "Founder and CEO",
                "is_founder": True,
                "display_order": 0,
            },
        )
        if spec["fill"] > 0.5:
            TeamMember.objects.get_or_create(
                startup=startup, full_name=f"{random.choice(['Sara', 'Mikias', 'Tsion', 'Eyob'])} {random.choice(['Tadesse', 'Alemu', 'Worku', 'Kebede'])}",
                defaults={
                    "role_title": random.choice(["Operations lead", "Head of finance", "CTO"]),
                    "is_founder": spec["fill"] > 0.8,
                    "display_order": 1,
                },
            )

    def _seed_disclosure(self, startup, spec):
        answers = DISCLOSURE_ANSWERS.get(spec["slug"], {})
        fields = {field.key: field for field in DisclosureField.objects.all()}

        # Long-form answers come from the company spec so they read like a real
        # founder wrote them, not like a fixture.
        if spec.get("milestone"):
            answers = {**answers, "key_milestone": spec["milestone"]}
        if spec.get("risks"):
            answers = {**answers, "declared_risks": spec["risks"]}

        for key, value in answers.items():
            field = fields.get(key)
            if field is None or value is None:
                continue
            defaults = {
                "value_text": "", "value_number": None,
                "value_boolean": None, "value_date": None,
            }
            if field.field_type == FieldType.BOOLEAN:
                defaults["value_boolean"] = bool(value)
            elif field.field_type in (FieldType.NUMBER, FieldType.MONEY):
                defaults["value_number"] = Decimal(str(value))
            else:
                defaults["value_text"] = str(value)
            DisclosureValue.objects.update_or_create(
                startup=startup, field=field, defaults=defaults
            )

    def _seed_documents(self, startup, founder, moderator, spec):
        """
        Document metadata with no bytes behind it.

        The demo needs to show that a document exists and has been verified;
        seeding actual files would put fake licences on disk, which is worse
        than useless. Uploading a real one through the API works normally.
        """
        plan = DOC_PLAN.get(spec["slug"], {"docs": [], "verified": []})
        wanted = list(plan["docs"])
        verified_types = set(plan["verified"])
        if spec["legal_form"] == LegalForm.NOT_REGISTERED:
            wanted = []
            verified_types = set()

        for doc_type in wanted:
            document, _ = Document.objects.get_or_create(
                startup=startup, doc_type=doc_type,
                defaults={
                    "title": DocumentType(doc_type).label,
                    "original_filename": f"{startup.slug}-{doc_type}.pdf",
                    "content_type": "application/pdf",
                    "size_bytes": random.randint(120_000, 900_000),
                    "uploaded_by": founder,
                },
            )
            if doc_type in verified_types:
                Verification.objects.get_or_create(
                    document=document, subject_type=SubjectType.DOCUMENT,
                    defaults={
                        "startup": startup,
                        "method": VerificationMethod.DOCUMENT_REVIEW,
                        "status": VerificationStatus.VERIFIED,
                        "verified_by": moderator,
                        "verified_by_name": moderator.full_name,
                        "verified_at": timezone.now() - timedelta(days=random.randint(3, 60)),
                        "evidence_reference": startup.licence_number,
                        "note": "Checked against the licence number on file.",
                    },
                )
            else:
                # Unverified uploads become real work in the moderator queue, so
                # the console has something to do the moment the demo starts.
                ReviewQueueItem.objects.get_or_create(
                    document=document,
                    item_type=ReviewQueueItem.ItemType.DOCUMENT_VERIFICATION,
                    defaults={"startup": startup, "submitted_by": founder},
                )

        if spec["verified"]:
            Verification.objects.get_or_create(
                startup=startup, subject_type=SubjectType.STARTUP, document=None,
                defaults={
                    "method": VerificationMethod.REGISTRY_CHECK,
                    "status": VerificationStatus.VERIFIED,
                    "verified_by": moderator,
                    "verified_by_name": moderator.full_name,
                    "verified_at": timezone.now() - timedelta(days=random.randint(2, 40)),
                    "evidence_reference": startup.licence_number,
                    "note": "Trade licence cross-checked against the MoTRI register.",
                },
            )

    # -- activity -----------------------------------------------------------
    def _seed_signals_and_watchlists(self, startups, investors):
        weights = {
            "medhanit": 24, "nisir-electromechanical": 31, "berhan-solar": 19,
            "tikur-abay-logistics": 14, "qene-learning": 11, "megaleio-trading": 9,
            "bete-build": 8, "addis-agri-link": 6, "gojo-stays": 4, "shega-pay": 17,
            "tena-connect": 2,
        }
        # shega-pay carries high signal on an unverified profile on purpose: it
        # is the case the risk ruleset is meant to catch, and the demo should
        # show the flag firing on real seeded data.
        signal_users = list(User.objects.filter(role__in=[Role.INVESTOR, Role.STARTUP]))
        for slug, count in weights.items():
            startup = startups.get(slug)
            if startup is None:
                continue
            chosen = random.sample(signal_users, min(count, len(signal_users)))
            for user in chosen:
                Signal.objects.get_or_create(startup=startup, user=user)
            startup.signal_count = count
            startup.save(update_fields=["signal_count"])

        for profile in investors[:2]:
            for slug in random.sample(list(startups), 3):
                WatchlistItem.objects.get_or_create(
                    investor=profile, startup=startups[slug],
                    defaults={"note": "Shortlisted from the discovery feed."},
                )
        self.stdout.write("  signals and watchlists")

    def _seed_intros(self, startups, investors):
        plan = [
            ("nisir-electromechanical", 0, IntroStatus.ACCEPTED,
             "I run a manufacturing business in Akaky and I have looked at your "
             "verified licence and financial summary. I would like to talk about "
             "the second CNC line — specifically how you have costed the raw "
             "material buffer."),
            ("medhanit", 1, IntroStatus.ACCEPTED,
             "Diaspora investor focused on health. Your 40-pharmacy number with no "
             "paid marketing is the reason I am writing. I would like to understand "
             "the wholesaler credit exposure you flagged as a risk."),
            ("berhan-solar", 1, IntroStatus.PENDING,
             "Interested in the pay-as-you-go model and how you are pricing the "
             "18-month repayment risk with 14 months of history."),
            ("tikur-abay-logistics", 0, IntroStatus.PENDING,
             "The spoilage reduction from timing alone is striking. I would like to "
             "discuss the cold room economics before you buy the vehicles."),
            ("qene-learning", 2, IntroStatus.DECLINED,
             "Looking at education businesses with seasonal revenue profiles."),
        ]
        for slug, investor_index, status_value, message in plan:
            startup = startups.get(slug)
            if startup is None or investor_index >= len(investors):
                continue
            investor = investors[investor_index]
            intro, created = IntroRequest.objects.get_or_create(
                startup=startup, investor=investor,
                defaults={
                    "message": message,
                    "status": status_value,
                    "consent_given_at": timezone.now() - timedelta(days=random.randint(1, 20)),
                    "consent_policy_version": settings.JEBENA["POLICY_VERSION"],
                    "responded_at": (
                        timezone.now() - timedelta(days=random.randint(0, 5))
                        if status_value != IntroStatus.PENDING
                        else None
                    ),
                },
            )
            if created:
                IntroRequestEvent.objects.create(
                    intro_request=intro,
                    event_type=IntroRequestEvent.EventType.CREATED,
                    actor=investor.user,
                )
                if status_value == IntroStatus.ACCEPTED:
                    IntroRequestEvent.objects.create(
                        intro_request=intro,
                        event_type=IntroRequestEvent.EventType.ACCEPTED,
                        actor=startup.created_by,
                    )
                    IntroRequestEvent.objects.create(
                        intro_request=intro,
                        event_type=IntroRequestEvent.EventType.CONTACT_REVEALED,
                        actor=startup.created_by,
                    )
        self.stdout.write(f"  {len(plan)} introduction requests")

    # -- money --------------------------------------------------------------
    def _seed_campaign(self, startups, investors, admin):
        """
        One live community campaign with real money in the ledger.

        Nisir is the right subject: verified, licensed, high readiness, and
        import-substituting manufacturing — exactly the profile the need index
        is built to surface.
        """
        startup = startups.get("nisir-electromechanical")
        if startup is None:
            return

        campaign, created = Campaign.objects.get_or_create(
            slug="nisir-second-line",
            defaults={
                "tenant": startup.tenant,
                "startup": startup,
                "title_en": "A second production line at Akaky",
                "title_am": "በአቃቂ ሁለተኛ የማምረቻ መስመር",
                "summary_en": "Help put a second CNC line into a workshop that already replaces imports.",
                "summary_am": "ከውጭ የሚገቡ ምርቶችን በሚተካ ወርክሾፕ ውስጥ ሁለተኛ የCNC መስመር ለመትከል ይርዱ።",
                "story_en": (
                    "Nisir has been machining electromechanical components in Akaky "
                    "since 2019. Every unit that leaves the workshop is one that did "
                    "not have to be imported, and the two state utilities we supply "
                    "used to wait four months for the same part.\n\n"
                    "One line is now at capacity. A second press takes us from 600 to "
                    "1,600 units a month and lets us hold the raw-material buffer that "
                    "makes a four-week quote possible instead of a four-month one. "
                    "That buffer also means eleven more people on the floor.\n\n"
                    "This is a community campaign. You are not buying a share of Nisir "
                    "and there is no repayment — this is a contribution towards "
                    "equipment, and what you get back is named on the reward tiers."
                ),
                "story_am": (
                    "ንስር ከ2019 ጀምሮ በአቃቂ ኤሌክትሮሜካኒካል ክፍሎችን ሲያመርት ቆይቷል። ከወርክሾፑ የሚወጣ "
                    "እያንዳንዱ ምርት ከውጭ መግባት ያልነበረበት ነው።\n\n"
                    "አንድ መስመር አሁን ሙሉ አቅሙ ላይ ደርሷል። ሁለተኛ ማሽን በወር ከ600 ወደ 1,600 ምርቶች "
                    "ያሳድገናል፤ እንዲሁም ተጨማሪ አስራ አንድ ሰዎችን ለመቅጠር ያስችለናል።\n\n"
                    "ይህ የማህበረሰብ ዘመቻ ነው። የንስርን አክሲዮን አይገዙም፤ የገንዘብ ተመላሽም የለም።"
                ),
                "use_of_funds_en": (
                    "1,200,000 ETB — CNC press, delivered and installed at Akaky.\n"
                    "450,000 ETB — raw-material buffer covering 90 days of lead time.\n"
                    "220,000 ETB — three-phase power upgrade and floor works.\n"
                    "130,000 ETB — operator training for six staff on the new line."
                ),
                "use_of_funds_am": (
                    "1,200,000 ብር — የCNC ማሽን፣ በአቃቂ ተጭኖ ተተክሎ።\n"
                    "450,000 ብር — የ90 ቀናት የጥሬ ዕቃ ክምችት።\n"
                    "220,000 ብር — የሶስት ፌዝ የኃይል ማሻሻያ እና የወለል ሥራ።\n"
                    "130,000 ብር — ለስድስት ሠራተኞች የማሽን ስልጠና።"
                ),
                "delivery_commitment_en": (
                    "Every contributor gets a monthly build update with photographs "
                    "from the floor until the line is running, and a named thank-you "
                    "on the workshop wall. Reward tiers deliver within 90 days of the "
                    "line commissioning, which we expect by March 2027."
                ),
                "delivery_commitment_am": (
                    "እያንዳንዱ ደጋፊ መስመሩ እስኪሠራ ድረስ ወርሃዊ የግንባታ ሪፖርት ከፎቶ ጋር ያገኛል፤ "
                    "እንዲሁም በወርክሾፑ ግድግዳ ላይ በስም ምስጋና ይቀርባል።"
                ),
                "target_birr": Decimal("2000000.00"),
                "minimum_viable_birr": Decimal("1200000.00"),
                "funding_model": FundingModel.REWARD_DONATION,
                "status": CampaignStatus.LIVE,
                "starts_at": timezone.now() - timedelta(days=18),
                "ends_at": timezone.now() + timedelta(days=12),
                "approved_by": admin,
                "approved_at": timezone.now() - timedelta(days=18),
                "payout_account_name": "Nisir Electromechanical Industries and Trading PLC",
                "payout_bank_code": "cbe",
                "payout_account_number": "1000234567890",
                "created_by": startup.created_by,
            },
        )

        if created:
            tiers = [
                ("Named supporter", "የተጠቀሰ ደጋፊ", "Your name on the workshop wall and monthly build updates.", 250),
                ("Workshop visit", "የወርክሾፕ ጉብኝት", "Everything above, plus a tour of the Akaky floor when the line runs.", 2500),
                ("First-run component", "የመጀመሪያ ምርት", "Everything above, plus a component from the first production run, engraved.", 10000),
            ]
            for order, (title_en, title_am, description, minimum) in enumerate(tiers):
                CampaignReward.objects.create(
                    campaign=campaign, title_en=title_en, title_am=title_am,
                    description_en=description, minimum_birr=Decimal(minimum),
                    display_order=order,
                    estimated_delivery=(timezone.now() + timedelta(days=240)).date(),
                )

            Verification.objects.create(
                campaign=campaign, subject_type=SubjectType.CAMPAIGN,
                method=VerificationMethod.DOCUMENT_REVIEW,
                status=VerificationStatus.VERIFIED,
                verified_by=admin, verified_by_name=admin.full_name,
                verified_at=timezone.now() - timedelta(days=18),
                note="Payout account confirmed in the company name. Quotes on file for the press.",
            )

            # Real contributions through the payment service, so the ledger,
            # the fee lines and the totals are all genuinely computed rather
            # than written directly.
            contributors = [
                (investors[1].user, Decimal("25000.00"), "For the buffer. This is the bit nobody funds."),
                (investors[0].user, Decimal("50000.00"), "Neighbour in Akaky. Good luck with the install."),
                (investors[2].user, Decimal("10000.00"), ""),
            ]
            founders = list(User.objects.filter(role=Role.STARTUP)[:6])
            for founder in founders:
                contributors.append((founder, Decimal(random.choice([500, 1000, 2500, 5000])), ""))

            settled = 0
            for user, amount, message in contributors:
                try:
                    contribution = start_contribution(
                        campaign=campaign, amount=amount, contributor=user,
                        contributor_email=user.email, message=message,
                        terms_ack=True,
                    )
                    settle_contribution(contribution=contribution)
                    settled += 1
                except Exception as exc:  # pragma: no cover - seeding only
                    self.stdout.write(self.style.WARNING(f"    contribution skipped: {exc}"))

            campaign.refresh_from_db()
            self.stdout.write(
                f"  campaign '{campaign.slug}': {settled} contributions, "
                f"{campaign.raised_birr} of {campaign.target_birr} ETB raised, "
                f"held balance {campaign.held_balance_birr} ETB"
            )

        # A second campaign, still in review, so the console queue is not empty.
        berhan = startups.get("berhan-solar")
        if berhan is not None:
            pending, made = Campaign.objects.get_or_create(
                slug="berhan-400-systems",
                defaults={
                    "tenant": berhan.tenant,
                    "startup": berhan,
                    "title_en": "400 solar home systems for three woredas",
                    "title_am": "ለሶስት ወረዳዎች 400 የፀሐይ ኃይል ሥርዓቶች",
                    "summary_en": "Light and phone charging for 400 off-grid households in Amhara.",
                    "target_birr": Decimal("1500000.00"),
                    "minimum_viable_birr": Decimal("800000.00"),
                    "use_of_funds_en": (
                        "1,050,000 ETB for 400 home systems at landed cost, 300,000 ETB "
                        "for the field agent network across three woredas, and 150,000 "
                        "ETB for twelve months of warranty stock."
                    ),
                    "delivery_commitment_en": (
                        "Quarterly installation reports with household counts by woreda, "
                        "published to every contributor for two years."
                    ),
                    "status": CampaignStatus.IN_REVIEW,
                    "ends_at": timezone.now() + timedelta(days=45),
                    "payout_account_name": "Berhan Solar PLC",
                    "payout_bank_code": "awash",
                    "payout_account_number": "0100987654321",
                    "created_by": berhan.created_by,
                },
            )
            if made:
                ReviewQueueItem.objects.create(
                    item_type=ReviewQueueItem.ItemType.CAMPAIGN_APPROVAL,
                    campaign=pending, startup=berhan, submitted_by=berhan.created_by,
                )

    # -- report -------------------------------------------------------------
    def _report(self, startups):
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self.stdout.write("")
        self.stdout.write("  Readiness spread (this is what the ring shows):")
        for startup in Startup.objects.order_by("-readiness_score"):
            bar = "█" * (startup.readiness_score // 5)
            self.stdout.write(
                f"    {startup.readiness_score:>3}%  {bar:<20} {startup.name_en[:44]}"
            )
        self.stdout.write("")
        self.stdout.write("  Sign in with any of these — password for all: " + DEMO_PASSWORD)
        self.stdout.write("    superadmin@jebena.link             superadmin")
        self.stdout.write("    admin@jebena.link                  admin")
        self.stdout.write("    moderator@jebena.link              moderator")
        self.stdout.write("    thewodros.investor@nisir.example.et investor (accredited)")
        self.stdout.write("    hiwot@diasporafund.example         investor (diaspora)")
        self.stdout.write("    thewodros@nisir.example.et         startup")
        self.stdout.write("    bamlak@medhanit.example.et         startup")
        self.stdout.write("")
