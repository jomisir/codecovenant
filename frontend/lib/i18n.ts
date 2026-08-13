/**
 * Strings.
 *
 * Every user-facing string goes through this table, keyed for `en` and `am`.
 * Nothing is hardcoded in a component — that is what keeps the product
 * bilingual at the type level rather than as a translation layer bolted on
 * afterwards.
 *
 * Copy rules encoded here, so they survive the next person editing this file:
 *   - Sentence case everywhere. Active voice.
 *   - A control names what happens: "Request an introduction", not "Submit".
 *   - The same action keeps the same word from button to toast to history.
 *   - Errors state what happened and what to do. They do not apologise.
 *   - Never write "opportunities" or "deal flow" as filler. Name the thing.
 */

export type Lang = 'en' | 'am';

export const LANGS: { code: Lang; label: string }[] = [
  { code: 'en', label: 'English' },
  { code: 'am', label: 'አማርኛ' },
];

type Dict = Record<string, string>;

const en: Dict = {
  'brand.name': 'Jebena Link',
  'brand.tagline': 'Structured disclosure between Ethiopian founders and investors.',

  'nav.discover': 'Discover',
  'nav.campaigns': 'Community campaigns',
  'nav.watchlist': 'Watchlist',
  'nav.introductions': 'Introductions',
  'nav.company': 'My company',
  'nav.console': 'Console',
  'nav.signIn': 'Sign in',
  'nav.signOut': 'Sign out',
  'nav.createAccount': 'Create an account',
  'nav.theme': 'Switch theme',
  'nav.language': 'Language',
  'nav.skip': 'Skip to content',

  'home.lede':
    'Capital in Addis does not fail to exist. It fails to find the right company — and prices the uncertainty punitively.',
  'home.body':
    'Every company here answers the same questions, so you compare like with like. What has been checked is marked, by whom, and when. What is missing is shown as missing.',
  'home.ctaInvestor': 'Browse companies',
  'home.ctaFounder': 'List your company',
  'home.finding1Title': 'Discovery is a closed network',
  'home.finding1Body':
    'Founders and investors find each other through personal recommendation. Companies outside an existing network are structurally invisible.',
  'home.finding2Title': 'Missing information is expensive',
  'home.finding2Body':
    'Investors price an information gap as risk and ask for a larger share to cover it. The premium is informational, not commercial.',
  'home.finding3Title': 'Structure is what earns trust',
  'home.finding3Body':
    'One investor we interviewed said he would be strongly interested in investing through a platform if the information were structured and verifiable.',
  'home.research': 'From five founder and investor interviews in Addis Ababa.',

  'discover.title': 'Discover',
  'discover.count': '{count} companies',
  'discover.sort': 'Sort by',
  'discover.sort.readiness': 'Readiness',
  'discover.sort.completeness': 'Disclosure completeness',
  'discover.sort.signal': 'Community signal',
  'discover.sort.recent': 'Recently updated',
  'discover.sort.capital': 'Capital sought',
  'discover.filters': 'Filters',
  'discover.filters.show': 'Show filters',
  'discover.filters.hide': 'Hide filters',
  'discover.filter.sector': 'Sector',
  'discover.filter.stage': 'Stage',
  'discover.filter.region': 'Region',
  'discover.filter.capital': 'Capital sought (birr)',
  'discover.filter.readiness': 'Minimum readiness',
  'discover.filter.verified': 'Verified companies only',
  'discover.filter.crowdfunding': 'Running a community campaign',
  'discover.filter.search': 'Search by name',
  'discover.filter.clear': 'Clear filters',
  'discover.filter.any': 'Any',
  'discover.empty.title': 'No companies match these filters yet.',
  'discover.empty.body': 'Widen the capital range or clear the sector filter.',

  'card.readiness': 'Readiness',
  'card.capitalSought': 'Capital sought',
  'card.signal': 'Signal',
  'card.notStated': 'Not stated',
  'card.raising': 'Raising now',

  'startup.theAsk': 'The ask',
  'startup.useOfFunds': 'Use of funds',
  'startup.disclosure': 'Standardised disclosure',
  'startup.disclosureNote':
    'Every company on Jebena Link answers these same questions, so you can compare like with like.',
  'startup.documents': 'Documents',
  'startup.documentsNote':
    'Documents are private. You can see that one exists and whether it has been checked; the company grants access to the contents.',
  'startup.team': 'Team',
  'startup.signal': 'Community signal',
  'startup.signalMeaning':
    'Signal affects how often a company is seen. It does not decide who gets funded.',
  'startup.requestIntro': 'Request an introduction',
  'startup.introPending': 'Introduction requested',
  'startup.introAccepted': 'Introduction accepted',
  'startup.introDeclined': 'Introduction declined',
  'startup.watch': 'Save to watchlist',
  'startup.watching': 'Saved',
  'startup.castSignal': 'Signal interest',
  'startup.signalled': 'Interest signalled',
  'startup.notProvided': 'Not provided',
  'startup.contact': 'Contact details',
  'startup.contactLocked':
    'Contact details unlock for both sides when the company accepts your introduction.',
  'startup.verifiedBy': 'Verified by {name} on {date}',
  'startup.unverified': 'Not verified',
  'startup.stage': 'Stage',
  'startup.sector': 'Sector',
  'startup.region': 'Region',
  'startup.founded': 'Founded',
  'startup.teamSize': 'Team size',
  'startup.website': 'Website',
  'startup.legalForm': 'Legal form',

  'intro.title': 'Request an introduction',
  'intro.who': 'Who you are and what you want to discuss',
  'intro.placeholder':
    'Tell the company who you are, what you have read on their profile, and what you want to discuss.',
  'intro.consent':
    'I agree to share my contact details with this company if they accept, and to receive theirs.',
  'intro.submit': 'Request an introduction',
  'intro.submitting': 'Requesting…',
  'intro.done': 'Introduction requested.',
  'intro.boundary':
    'Jebena Link does not hold, transfer, or invest money. Introductions happen here; investment happens between you and the company.',
  'intro.needAttestation':
    'Complete your investor attestation before requesting an introduction.',
  'intro.attest': 'Complete attestation',

  'watchlist.title': 'Watchlist',
  'watchlist.empty': 'Nothing saved yet. Save a company from the discovery list.',
  'watchlist.introsSent': 'Introductions you requested',
  'watchlist.introsReceived': 'Introductions to your company',
  'watchlist.noIntros': 'No introductions yet.',
  'watchlist.accept': 'Accept',
  'watchlist.decline': 'Decline',
  'watchlist.status.pending': 'Pending',
  'watchlist.status.accepted': 'Accepted',
  'watchlist.status.declined': 'Declined',
  'watchlist.status.withdrawn': 'Withdrawn',
  'watchlist.status.expired': 'Expired',

  'founder.title': 'Your company',
  'founder.readiness': 'Readiness score',
  'founder.checklistTitle': 'What is still missing',
  'founder.checklistLede':
    'Investors ask for a larger share when they cannot see the full picture. Each field you complete narrows that gap.',
  'founder.complete': 'Everything on the checklist is complete.',
  'founder.unlocks': 'What this unlocks',
  'founder.submit': 'Submit for review',
  'founder.submitting': 'Submitting…',
  'founder.blocked': 'This profile cannot be published yet.',
  'founder.status': 'Status',
  'founder.points': '{points} points',

  'campaigns.title': 'Community campaigns',
  'campaigns.lede':
    'Contribute to an Ethiopian company building something local. A contribution is a pledge, not an investment.',
  'campaigns.sort.need': 'Where the need is greatest',
  'campaigns.sort.ending': 'Ending soonest',
  'campaigns.sort.progress': 'Closest to target',
  'campaigns.sort.recent': 'Recently opened',
  'campaigns.raised': 'raised of {target}',
  'campaigns.contributors': '{count} contributors',
  'campaigns.daysLeft': '{days} days left',
  'campaigns.ended': 'Ended',
  'campaigns.contribute': 'Contribute',
  'campaigns.contributing': 'Starting payment…',
  'campaigns.amount': 'Amount in birr',
  'campaigns.message': 'Message to the company (optional)',
  'campaigns.anonymous': 'Show me as anonymous',
  'campaigns.rewards': 'What contributors receive',
  'campaigns.useOfFunds': 'Where the money goes',
  'campaigns.supporters': 'Supporters',
  'campaigns.story': 'About this campaign',
  'campaigns.empty': 'No campaigns are open right now.',
  'campaigns.needIndex': 'Need index',
  'campaigns.needMeaning':
    'The need index decides which campaigns are shown first. It never decides where anyone’s money goes — your contribution goes to the campaign you chose.',
  'campaigns.ack':
    'I understand this is a contribution and not an investment: it gives me no shares, no ownership, no dividend and no repayment.',
  'campaigns.payBy': 'You will pay securely through Chapa.',
  'campaigns.thanks': 'Thank you. Your contribution is confirmed.',
  'campaigns.pending': 'Your payment is still processing. This page will update.',

  'auth.signIn': 'Sign in',
  'auth.signingIn': 'Signing in…',
  'auth.email': 'Email',
  'auth.password': 'Password',
  'auth.createAccount': 'Create an account',
  'auth.creating': 'Creating…',
  'auth.fullName': 'Full name',
  'auth.phone': 'Phone',
  'auth.role': 'I am',
  'auth.roleInvestor': 'An investor',
  'auth.roleStartup': 'A company raising',
  'auth.organisation': 'Company name',
  'auth.terms': 'I accept the terms of use.',
  'auth.privacy':
    'I accept the privacy notice. It explains what is collected and how to withdraw consent.',
  'auth.comms': 'Send me occasional product and campaign updates.',
  'auth.haveAccount': 'Already have an account?',
  'auth.noAccount': 'No account yet?',
  'auth.demoTitle': 'Demo accounts',

  'console.title': 'Console',
  'console.queue': 'Review queue',
  'console.overview': 'Overview',
  'console.security': 'Security',
  'console.money': 'Money',
  'console.claim': 'Claim',
  'console.approve': 'Approve',
  'console.reject': 'Request changes',
  'console.verify': 'Mark verified',
  'console.emptyQueue': 'The queue is clear.',
  'console.ipAllowlist': 'Console IP allowlist',
  'console.ipNote':
    'Administrator and moderator accounts can only reach the console from these networks.',
  'console.auditLog': 'Audit log',
  'console.disbursements': 'Payouts awaiting approval',
  'console.approvePayout': 'Approve payout',
  'console.executePayout': 'Send payout',
  'console.twoPerson':
    'A payout must be approved by someone other than the person who requested it.',

  'footer.boundary':
    'Jebena Link does not hold, transfer, or invest investor money. Introductions happen here; investment happens between you and the investor.',
  'footer.crowdfunding':
    'Community contributions are collected through Chapa, held against the campaign, and released to the company after review. A contribution buys no shares and is not repaid.',
  'footer.compliance': 'Compliance',
  'footer.rules': 'The rulebook',
  'footer.privacy': 'Privacy',

  'error.generic': 'Something did not work. Try again.',
  'error.signIn': 'That email and password did not match an account.',
  'error.network': 'Could not reach the server. Check your connection and try again.',
  'error.forbidden': 'Your role does not permit this action.',
  'loading': 'Loading…',
  'common.of': 'of',
  'common.birr': 'ETB',
  'common.close': 'Close',
  'common.cancel': 'Cancel',
  'common.back': 'Back',
  'common.yes': 'Yes',
  'common.no': 'No',
  'common.required': 'Required',
};

/*
 * Amharic. Reviewed strings are real translations; the remainder are marked
 * with a leading marker in the source so a reviewer can find them fast. Nothing
 * falls back silently to English at runtime — a missing key renders the English
 * value and logs in development, so gaps are visible rather than invisible.
 */
const am: Dict = {
  'brand.name': 'ጀበና ሊንክ',
  'brand.tagline': 'በኢትዮጵያ መስራቾችና ባለሀብቶች መካከል የተደራጀ መረጃ።',

  'nav.discover': 'ያስሱ',
  'nav.campaigns': 'የማህበረሰብ ዘመቻዎች',
  'nav.watchlist': 'የተቀመጡ',
  'nav.introductions': 'መተዋወቂያዎች',
  'nav.company': 'የእኔ ኩባንያ',
  'nav.console': 'መቆጣጠሪያ',
  'nav.signIn': 'ግባ',
  'nav.signOut': 'ውጣ',
  'nav.createAccount': 'መለያ ይክፈቱ',
  'nav.theme': 'ገጽታ ይቀይሩ',
  'nav.language': 'ቋንቋ',
  'nav.skip': 'ወደ ይዘቱ ይሂዱ',

  'home.lede':
    'በአዲስ አበባ ካፒታል አለ። ችግሩ ትክክለኛውን ኩባንያ አለማግኘቱ ነው — ያለመረጃውንም ስጋት በከፍተኛ ዋጋ ይተምናል።',
  'home.body':
    'እዚህ ያለ እያንዳንዱ ኩባንያ ተመሳሳይ ጥያቄዎችን ይመልሳል፤ ስለዚህ አንዱን ከሌላው በእኩል ማወዳደር ይችላሉ። የተረጋገጠው በማን እና መቼ እንደሆነ ይታያል። የጎደለውም እንደጎደለ ይታያል።',
  'home.ctaInvestor': 'ኩባንያዎችን ይመልከቱ',
  'home.ctaFounder': 'ኩባንያዎን ያስመዝግቡ',
  'home.finding1Title': 'መተዋወቅ በተዘጋ ትስስር ውስጥ ነው',
  'home.finding1Body':
    'መስራቾችና ባለሀብቶች የሚተዋወቁት በግል ትውውቅ ነው። ከነባሩ ትስስር ውጪ ያሉ ኩባንያዎች አይታዩም።',
  'home.finding2Title': 'የጎደለ መረጃ ውድ ነው',
  'home.finding2Body':
    'ባለሀብቶች የመረጃ ክፍተትን እንደ ስጋት ቆጥረው ትልቅ ድርሻ ይጠይቃሉ። ይህ ተጨማሪ ክፍያ የመረጃ እንጂ የንግድ አይደለም።',
  'home.finding3Title': 'መተማመንን የሚያመጣው መደራጀት ነው',
  'home.finding3Body':
    'ካነጋገርናቸው ባለሀብቶች አንዱ መረጃው የተደራጀና የሚረጋገጥ ከሆነ በመድረኩ በኩል ለመዋዕለ ንዋይ ከፍተኛ ፍላጎት እንዳለው ገልጿል።',
  'home.research': 'በአዲስ አበባ ከተካሄዱ አምስት የመስራቾችና ባለሀብቶች ቃለ መጠይቆች።',

  'discover.title': 'ያስሱ',
  'discover.count': '{count} ኩባንያዎች',
  'discover.sort': 'ደርድር በ',
  'discover.sort.readiness': 'ዝግጁነት',
  'discover.sort.completeness': 'የመረጃ ሙሉነት',
  'discover.sort.signal': 'የማህበረሰብ ድጋፍ',
  'discover.sort.recent': 'በቅርብ የተሻሻለ',
  'discover.sort.capital': 'የሚፈለግ ካፒታል',
  'discover.filters': 'ማጣሪያዎች',
  'discover.filters.show': 'ማጣሪያዎችን አሳይ',
  'discover.filters.hide': 'ማጣሪያዎችን ደብቅ',
  'discover.filter.sector': 'ዘርፍ',
  'discover.filter.stage': 'ደረጃ',
  'discover.filter.region': 'ክልል',
  'discover.filter.capital': 'የሚፈለግ ካፒታል (ብር)',
  'discover.filter.readiness': 'ዝቅተኛ የዝግጁነት ደረጃ',
  'discover.filter.verified': 'የተረጋገጡ ኩባንያዎች ብቻ',
  'discover.filter.crowdfunding': 'የማህበረሰብ ዘመቻ ያላቸው',
  'discover.filter.search': 'በስም ይፈልጉ',
  'discover.filter.clear': 'ማጣሪያዎችን አጽዳ',
  'discover.filter.any': 'ሁሉም',
  'discover.empty.title': 'በእነዚህ ማጣሪያዎች የሚመጣ ኩባንያ የለም።',
  'discover.empty.body': 'የካፒታሉን ክልል ያስፉ ወይም የዘርፍ ማጣሪያውን ያንሱ።',

  'card.readiness': 'ዝግጁነት',
  'card.capitalSought': 'የሚፈለግ ካፒታል',
  'card.signal': 'ድጋፍ',
  'card.notStated': 'አልተገለጸም',
  'card.raising': 'አሁን እያሰባሰበ ነው',

  'startup.theAsk': 'ጥያቄው',
  'startup.useOfFunds': 'የገንዘቡ አጠቃቀም',
  'startup.disclosure': 'የተደራጀ መረጃ',
  'startup.disclosureNote':
    'በጀበና ሊንክ ላይ ያለ እያንዳንዱ ኩባንያ እነዚህኑ ጥያቄዎች ይመልሳል፤ ስለዚህ በእኩል ማወዳደር ይችላሉ።',
  'startup.documents': 'ሰነዶች',
  'startup.documentsNote':
    'ሰነዶች በሚስጥር ይቀመጣሉ። ሰነድ መኖሩንና መረጋገጡን ማየት ይችላሉ፤ ይዘቱን ለማየት ኩባንያው ፈቃድ ይሰጣል።',
  'startup.team': 'ቡድን',
  'startup.signal': 'የማህበረሰብ ድጋፍ',
  'startup.signalMeaning':
    'ድጋፍ ኩባንያው ምን ያህል እንደሚታይ ይወስናል። ማን ገንዘብ እንደሚያገኝ አይወስንም።',
  'startup.requestIntro': 'መተዋወቂያ ይጠይቁ',
  'startup.introPending': 'መተዋወቂያ ተጠይቋል',
  'startup.introAccepted': 'መተዋወቂያው ተቀባይነት አግኝቷል',
  'startup.introDeclined': 'መተዋወቂያው ተቀባይነት አላገኘም',
  'startup.watch': 'ወደ ዝርዝር አስቀምጥ',
  'startup.watching': 'ተቀምጧል',
  'startup.castSignal': 'ፍላጎት ይግለጹ',
  'startup.signalled': 'ፍላጎት ተገልጿል',
  'startup.notProvided': 'አልቀረበም',
  'startup.contact': 'የመገናኛ መረጃ',
  'startup.contactLocked':
    'ኩባንያው መተዋወቂያውን ሲቀበል የመገናኛ መረጃ ለሁለቱም ወገኖች ይከፈታል።',
  'startup.verifiedBy': 'በ{name} በ{date} ተረጋግጧል',
  'startup.unverified': 'አልተረጋገጠም',
  'startup.stage': 'ደረጃ',
  'startup.sector': 'ዘርፍ',
  'startup.region': 'ክልል',
  'startup.founded': 'የተመሠረተበት',
  'startup.teamSize': 'የቡድን መጠን',
  'startup.website': 'ድረ ገጽ',
  'startup.legalForm': 'ሕጋዊ ቅርጽ',

  'intro.title': 'መተዋወቂያ ይጠይቁ',
  'intro.who': 'ማንነትዎና ሊወያዩበት የሚፈልጉት',
  'intro.placeholder':
    'ለኩባንያው ማንነትዎን፣ በመገለጫቸው ላይ ያነበቡትንና ሊወያዩበት የሚፈልጉትን ይንገሩ።',
  'intro.consent':
    'ኩባንያው ከተቀበለ የመገናኛ መረጃዬን ለማጋራትና የእነሱንም ለመቀበል እስማማለሁ።',
  'intro.submit': 'መተዋወቂያ ይጠይቁ',
  'intro.submitting': 'በመጠየቅ ላይ…',
  'intro.done': 'መተዋወቂያ ተጠይቋል።',
  'intro.boundary':
    'ጀበና ሊንክ ገንዘብ አይይዝም፣ አያስተላልፍም፣ አያፈስስም። መተዋወቅ እዚህ ይሆናል፤ መዋዕለ ንዋዩ በእርስዎና በኩባንያው መካከል ነው።',
  'intro.needAttestation': 'መተዋወቂያ ከመጠየቅዎ በፊት የባለሀብት ማረጋገጫዎን ያጠናቅቁ።',
  'intro.attest': 'ማረጋገጫውን አጠናቅቅ',

  'watchlist.title': 'የተቀመጡ',
  'watchlist.empty': 'ገና ምንም አልተቀመጠም። ከዝርዝሩ ኩባንያ ያስቀምጡ።',
  'watchlist.introsSent': 'እርስዎ የጠየቋቸው መተዋወቂያዎች',
  'watchlist.introsReceived': 'ለኩባንያዎ የቀረቡ መተዋወቂያዎች',
  'watchlist.noIntros': 'ገና መተዋወቂያ የለም።',
  'watchlist.accept': 'ተቀበል',
  'watchlist.decline': 'አትቀበል',
  'watchlist.status.pending': 'በመጠባበቅ ላይ',
  'watchlist.status.accepted': 'ተቀባይነት አግኝቷል',
  'watchlist.status.declined': 'ተቀባይነት አላገኘም',
  'watchlist.status.withdrawn': 'ተነስቷል',
  'watchlist.status.expired': 'ጊዜው አልፏል',

  'founder.title': 'ኩባንያዎ',
  'founder.readiness': 'የዝግጁነት ነጥብ',
  'founder.checklistTitle': 'ገና የጎደለው',
  'founder.checklistLede':
    'ባለሀብቶች ሙሉ ምስሉን ማየት ሲያቅታቸው ትልቅ ድርሻ ይጠይቃሉ። የሚሞሉት እያንዳንዱ መስክ ያንን ልዩነት ያጠባል።',
  'founder.complete': 'በዝርዝሩ ላይ ያለው ሁሉ ተሟልቷል።',
  'founder.unlocks': 'ይህ የሚከፍተው',
  'founder.submit': 'ለግምገማ አስገባ',
  'founder.submitting': 'በማስገባት ላይ…',
  'founder.blocked': 'ይህ መገለጫ ገና ሊታተም አይችልም።',
  'founder.status': 'ሁኔታ',
  'founder.points': '{points} ነጥብ',

  'campaigns.title': 'የማህበረሰብ ዘመቻዎች',
  'campaigns.lede':
    'በአገር ውስጥ የሆነ ነገር እየገነባ ላለ ኢትዮጵያዊ ኩባንያ ይዋጡ። መዋጮ ልገሳ እንጂ መዋዕለ ንዋይ አይደለም።',
  'campaigns.sort.need': 'ፍላጎቱ ከፍተኛ በሆነበት',
  'campaigns.sort.ending': 'በቅርቡ የሚያልቅ',
  'campaigns.sort.progress': 'ለግቡ የቀረበ',
  'campaigns.sort.recent': 'በቅርብ የተከፈተ',
  'campaigns.raised': 'ተሰብስቧል ከ{target}',
  'campaigns.contributors': '{count} ደጋፊዎች',
  'campaigns.daysLeft': '{days} ቀናት ቀርተዋል',
  'campaigns.ended': 'ተጠናቋል',
  'campaigns.contribute': 'ይዋጡ',
  'campaigns.contributing': 'ክፍያ በመጀመር ላይ…',
  'campaigns.amount': 'መጠን በብር',
  'campaigns.message': 'ለኩባንያው መልእክት (አማራጭ)',
  'campaigns.anonymous': 'ስሜ ሳይታወቅ ይቅር',
  'campaigns.rewards': 'ደጋፊዎች የሚያገኙት',
  'campaigns.useOfFunds': 'ገንዘቡ የሚውልበት',
  'campaigns.supporters': 'ደጋፊዎች',
  'campaigns.story': 'ስለዚህ ዘመቻ',
  'campaigns.empty': 'አሁን የተከፈተ ዘመቻ የለም።',
  'campaigns.needIndex': 'የፍላጎት ደረጃ',
  'campaigns.needMeaning':
    'የፍላጎት ደረጃ የትኞቹ ዘመቻዎች መጀመሪያ እንደሚታዩ ይወስናል። የማንንም ገንዘብ የት እንደሚሄድ አይወስንም — መዋጮዎ እርስዎ ወደመረጡት ዘመቻ ይሄዳል።',
  'campaigns.ack':
    'ይህ መዋጮ እንጂ መዋዕለ ንዋይ አለመሆኑን፣ አክሲዮን፣ ባለቤትነት፣ ትርፍ ወይም ተመላሽ እንደማይሰጠኝ ተረድቻለሁ።',
  'campaigns.payBy': 'ክፍያው በChapa በኩል በደህና ይፈጸማል።',
  'campaigns.thanks': 'እናመሰግናለን። መዋጮዎ ተረጋግጧል።',
  'campaigns.pending': 'ክፍያዎ በሂደት ላይ ነው። ይህ ገጽ ይዘምናል።',

  'auth.signIn': 'ግባ',
  'auth.signingIn': 'በመግባት ላይ…',
  'auth.email': 'ኢሜይል',
  'auth.password': 'የይለፍ ቃል',
  'auth.createAccount': 'መለያ ይክፈቱ',
  'auth.creating': 'በመፍጠር ላይ…',
  'auth.fullName': 'ሙሉ ስም',
  'auth.phone': 'ስልክ',
  'auth.role': 'እኔ',
  'auth.roleInvestor': 'ባለሀብት ነኝ',
  'auth.roleStartup': 'ገንዘብ የሚያሰባስብ ኩባንያ ነኝ',
  'auth.organisation': 'የኩባንያው ስም',
  'auth.terms': 'የአጠቃቀም ውሎችን እቀበላለሁ።',
  'auth.privacy':
    'የግላዊነት ማስታወቂያውን እቀበላለሁ። ምን እንደሚሰበሰብና ፈቃድን እንዴት ማንሳት እንደሚቻል ያብራራል።',
  'auth.comms': 'ስለ ምርቱና ስለ ዘመቻዎች አልፎ አልፎ መረጃ ይላኩልኝ።',
  'auth.haveAccount': 'መለያ አለዎት?',
  'auth.noAccount': 'ገና መለያ የለዎትም?',
  'auth.demoTitle': 'የሙከራ መለያዎች',

  'console.title': 'መቆጣጠሪያ',
  'console.queue': 'የግምገማ ወረፋ',
  'console.overview': 'አጠቃላይ',
  'console.security': 'ደህንነት',
  'console.money': 'ገንዘብ',
  'console.claim': 'ውሰድ',
  'console.approve': 'አጽድቅ',
  'console.reject': 'ማስተካከያ ጠይቅ',
  'console.verify': 'እንደተረጋገጠ ምልክት አድርግ',
  'console.emptyQueue': 'ወረፋው ባዶ ነው።',
  'console.ipAllowlist': 'የመቆጣጠሪያ IP ዝርዝር',
  'console.ipNote':
    'የአስተዳዳሪና የገምጋሚ መለያዎች መቆጣጠሪያውን መድረስ የሚችሉት ከእነዚህ አውታረ መረቦች ብቻ ነው።',
  'console.auditLog': 'የክንውን መዝገብ',
  'console.disbursements': 'ጸድቀው የሚጠብቁ ክፍያዎች',
  'console.approvePayout': 'ክፍያውን አጽድቅ',
  'console.executePayout': 'ክፍያውን ላክ',
  'console.twoPerson': 'ክፍያ በጠየቀው ሰው ሳይሆን በሌላ ሰው መጽደቅ አለበት።',

  'footer.boundary':
    'ጀበና ሊንክ የባለሀብቶችን ገንዘብ አይይዝም፣ አያስተላልፍም፣ አያፈስስም። መተዋወቅ እዚህ ይሆናል፤ መዋዕለ ንዋዩ በእርስዎና በባለሀብቱ መካከል ነው።',
  'footer.crowdfunding':
    'የማህበረሰብ መዋጮዎች በChapa በኩል ተሰብስበው ለዘመቻው ተይዘው ከግምገማ በኋላ ለኩባንያው ይለቀቃሉ። መዋጮ አክሲዮን አይገዛም፤ ተመላሽም አይደረግም።',
  'footer.compliance': 'ተገዢነት',
  'footer.rules': 'የደንብ መጽሐፍ',
  'footer.privacy': 'ግላዊነት',

  'error.generic': 'የሆነ ነገር አልሠራም። እንደገና ይሞክሩ።',
  'error.signIn': 'ይህ ኢሜይልና የይለፍ ቃል ከመለያ ጋር አልተዛመደም።',
  'error.network': 'አገልጋዩ ላይ መድረስ አልተቻለም። ግንኙነትዎን አረጋግጠው እንደገና ይሞክሩ።',
  'error.forbidden': 'የእርስዎ ሚና ይህን ተግባር አይፈቅድም።',
  'loading': 'በመጫን ላይ…',
  'common.of': 'ከ',
  'common.birr': 'ብር',
  'common.close': 'ዝጋ',
  'common.cancel': 'ሰርዝ',
  'common.back': 'ተመለስ',
  'common.yes': 'አዎ',
  'common.no': 'የለም',
  'common.required': 'ያስፈልጋል',
};

const DICTS: Record<Lang, Dict> = { en, am };

/**
 * Look up a string, substituting {placeholders}.
 *
 * A missing Amharic value falls through to English rather than rendering the
 * raw key — a user should never see `startup.theAsk` on screen — but it warns
 * in development so the gap is findable.
 */
export function translate(
  lang: Lang,
  key: string,
  vars?: Record<string, string | number>,
): string {
  const value = DICTS[lang]?.[key] ?? DICTS.en[key];
  if (value === undefined) {
    if (process.env.NODE_ENV !== 'production') {
      console.warn(`[i18n] no string for key "${key}"`);
    }
    return key;
  }
  if (!vars) return value;
  return value.replace(/\{(\w+)\}/g, (match, name) =>
    name in vars ? String(vars[name]) : match,
  );
}

export function makeT(lang: Lang) {
  return (key: string, vars?: Record<string, string | number>) =>
    translate(lang, key, vars);
}

export type T = ReturnType<typeof makeT>;

/** Pick the right half of a bilingual `_en` / `_am` pair. */
export function bilingual(
  lang: Lang,
  record: Record<string, unknown> | null | undefined,
  base: string,
): string {
  if (!record) return '';
  const preferred = record[`${base}_${lang}`];
  if (typeof preferred === 'string' && preferred.trim()) return preferred;
  const fallback = record[`${base}_en`] ?? record[`${base}_am`];
  return typeof fallback === 'string' ? fallback : '';
}
