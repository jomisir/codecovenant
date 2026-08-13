/** Shapes returned by the Django API. Kept narrow — only what the UI reads. */

export type Sector = {
  id: string;
  slug: string;
  name_en: string;
  name_am: string;
};

export type Region = {
  id: string;
  slug: string;
  name_en: string;
  name_am: string;
  is_sub_city: boolean;
  parent_slug?: string | null;
};

export type VerificationInfo = {
  status: string;
  method: string;
  verified_by: string;
  verified_at: string;
  expires_at?: string | null;
  evidence_reference?: string;
} | null;

export type ActiveCampaign = {
  slug: string;
  title_en: string;
  title_am: string;
  target_birr: string;
  raised_birr: string;
  progress_pct: number;
  need_index: number;
  ends_at: string | null;
} | null;

export type StartupCard = {
  id: string;
  slug: string;
  name_en: string;
  name_am: string;
  tagline_en: string;
  tagline_am: string;
  sector: Sector | null;
  stage: string;
  stage_label: string;
  region: Region | null;
  sub_city: string;
  founded_year: number | null;
  capital_sought_birr: string | null;
  readiness_score: number;
  completeness_pct: number;
  signal_count: number;
  verification: VerificationInfo;
  has_signalled: boolean;
  is_watched: boolean;
  active_campaign: ActiveCampaign;
  published_at: string | null;
};

export type DisclosureRow = {
  key: string;
  group: string;
  label_en: string;
  label_am: string;
  help_en: string;
  help_am: string;
  field_type: string;
  enum_options: { value: string; label_en: string; label_am: string }[];
  is_required: boolean;
  weight: number;
  display_order: number;
  unlocks_en: string;
  unlocks_am: string;
  answered: boolean;
  value: string | number | boolean | null;
  updated_at: string | null;
};

export type DocumentRow = {
  id: string;
  doc_type: string;
  doc_type_label: string;
  title: string;
  original_filename: string;
  size_bytes: number;
  is_verified: boolean;
  verification: VerificationInfo;
  access: 'owner' | 'granted' | 'request';
  created_at: string;
};

export type TeamMember = {
  id: string;
  full_name: string;
  role_title: string;
  is_founder: boolean;
  bio_en: string;
  bio_am: string;
  linkedin_url: string;
};

export type ContactDetails = {
  unlocked_because: string;
  email: string;
  phone: string;
  contact_name: string;
  website: string;
} | null;

export type IntroState = {
  id?: string;
  status: string | null;
  created_at?: string;
  responded_at?: string | null;
  can_request: boolean;
} | null;

export type StartupDetail = StartupCard & {
  description_en: string;
  description_am: string;
  use_of_funds_en: string;
  use_of_funds_am: string;
  website: string;
  team_size: number | null;
  legal_form: string;
  status: string;
  team_members: TeamMember[];
  documents: DocumentRow[];
  disclosure: DisclosureRow[];
  contact: ContactDetails;
  intro_state: IntroState;
  created_at: string;
};

export type RuleOutcome = {
  rule_id: string;
  group: string;
  passed: boolean;
  severity: 'info' | 'warn' | 'block';
  points: number;
  max_points: number;
  message_en: string;
  message_am: string;
  remedy_en: string;
  remedy_am: string;
  unlocks_en: string;
  detail: Record<string, unknown>;
};

export type RuleReport = {
  ruleset: string;
  score: number;
  points: number;
  max_points: number;
  allowed: boolean;
  groups: Record<string, { points: number; max_points: number; pct: number }>;
  blockers: RuleOutcome[];
  warnings: RuleOutcome[];
  missing: RuleOutcome[];
  outcomes: RuleOutcome[];
};

export type CampaignCard = {
  id: string;
  slug: string;
  title_en: string;
  title_am: string;
  summary_en: string;
  summary_am: string;
  startup_name: string;
  startup_slug: string;
  sector: string | null;
  region: string | null;
  funding_model: string;
  funding_model_statement: string;
  target_birr: string;
  raised_birr: string;
  progress_pct: number;
  contributor_count: number;
  need_index: number;
  status: string;
  starts_at: string | null;
  ends_at: string | null;
  is_open_for_contributions: boolean;
  cover_image: string | null;
  created_at: string;
};

export type CampaignReward = {
  id: string;
  title_en: string;
  title_am: string;
  description_en: string;
  description_am: string;
  minimum_birr: string;
  quantity_available: number | null;
  quantity_claimed: number;
  is_available: boolean;
  estimated_delivery: string | null;
};

export type CampaignDetail = CampaignCard & {
  story_en: string;
  story_am: string;
  use_of_funds_en: string;
  use_of_funds_am: string;
  delivery_commitment_en: string;
  delivery_commitment_am: string;
  minimum_viable_birr: string | null;
  rewards: CampaignReward[];
  verification: { verified_by: string; verified_at: string; method: string } | null;
  my_contributions: {
    id: string;
    amount_birr: string;
    status: string;
    tx_ref: string;
    initiated_at: string;
    settled_at: string | null;
  }[];
  held_balance_birr: string | null;
  payout_account: { account_name: string; bank_code: string; account_masked: string } | null;
  approved_at: string | null;
};

export type IntroRequest = {
  id: string;
  startup_slug: string;
  startup_name: string;
  investor: {
    id: string;
    display_name: string;
    investor_type: string;
    organisation: string;
    bio_en: string;
    is_verified: boolean;
  };
  message: string;
  status: string;
  consent_given_at: string;
  responded_at: string | null;
  response_note: string;
  contact_unlocked: boolean;
  contact: {
    party: string;
    name: string;
    contact_name: string;
    email: string;
    phone: string;
  } | null;
  created_at: string;
};
