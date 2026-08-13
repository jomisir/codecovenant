import type { Metadata } from 'next';
import Link from 'next/link';

import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'Sandbox checkout' };
export const dynamic = 'force-dynamic';

/**
 * Stand-in for Chapa's hosted checkout when no CHAPA_SECRET_KEY is configured.
 *
 * With a real key the backend never sends anyone here — it returns Chapa's own
 * checkout URL. This page exists so the whole flow (initialise → pay → return →
 * settle → ledger → payout) is demonstrable with no keys and no network, which
 * is what you want the night before a pitch.
 */
export default async function SandboxCheckoutPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const lang = await getLang();
  const t = makeT(lang);
  const txRef = typeof params.tx_ref === 'string' ? params.tx_ref : '';

  return (
    <div className="shell" style={{ paddingBlock: '4rem', maxWidth: '36rem' }}>
      <div className="glass" style={{ padding: '2rem' }}>
        <span className="chip chip-alert">Sandbox</span>
        <h1 style={{ fontSize: 'var(--step-4)', marginTop: '0.8rem' }}>
          Chapa is running in sandbox mode
        </h1>
        <p className="muted" style={{ marginTop: '0.6rem' }}>
          No CHAPA_SECRET_KEY is configured, so no real payment is taken. Continue to
          settle this contribution against the campaign ledger exactly as a live
          payment would.
        </p>
        <p className="mono small" style={{ marginTop: '0.8rem' }}>
          {txRef}
        </p>
        <Link
          href={`/campaigns/thank-you?tx_ref=${encodeURIComponent(txRef)}`}
          className="btn btn-primary"
          style={{ marginTop: '1.4rem' }}
        >
          {t('campaigns.contribute')} →
        </Link>
      </div>
    </div>
  );
}
