/**
 * A verification badge.
 *
 * It always names the verifier and the date. An unattributed badge is worse
 * than no badge, so this component cannot render one: with no verifier or no
 * date it falls through to the "not verified" state rather than showing a tick
 * nobody stands behind.
 */

import { shortDate } from '@/lib/format';
import type { Lang, T } from '@/lib/i18n';

export type Verification = {
  status: string;
  method: string;
  verified_by: string;
  verified_at: string;
  expires_at?: string | null;
  evidence_reference?: string;
} | null;

export function VerificationBadge({
  verification,
  t,
  lang,
  compact = false,
}: {
  verification: Verification;
  t: T;
  lang: Lang;
  compact?: boolean;
}) {
  const attributable =
    verification &&
    verification.status === 'verified' &&
    verification.verified_by &&
    verification.verified_at;

  if (!attributable) {
    return (
      <span className="chip chip-alert" title={t('startup.unverified')}>
        {t('startup.unverified')}
      </span>
    );
  }

  const attribution = t('startup.verifiedBy', {
    name: verification.verified_by,
    date: shortDate(verification.verified_at, lang),
  });

  // The attribution is wrapped in its own element rather than left as a bare
  // text node. Inside an inline-flex chip a bare string becomes an anonymous
  // flex item, which will not wrap however the white-space property is set —
  // and this string is long enough to push a 360px page sideways.
  return (
    <span className="chip chip-verified" title={compact ? attribution : undefined}>
      <CheckIcon />
      <span className="chip-text">{attribution}</span>
    </span>
  );
}

function CheckIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true" fill="none">
      <path
        d="M3 8.5 6.2 11.7 13 4.9"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
