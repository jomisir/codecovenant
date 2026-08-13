import type { Metadata } from 'next';
import Link from 'next/link';

import { apiFetch } from '@/lib/api';
import { birr } from '@/lib/format';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'Thank you' };
export const dynamic = 'force-dynamic';

type Status = {
  tx_ref: string;
  status: string;
  amount_birr: string;
  settled_at: string | null;
  campaign: {
    slug: string;
    title_en: string;
    title_am: string;
    raised_birr: string;
    target_birr: string;
    progress_pct: number;
  };
};

export default async function ThankYouPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const lang = await getLang();
  const t = makeT(lang);
  const txRef = typeof params.tx_ref === 'string' ? params.tx_ref : null;

  // Hitting the status endpoint also verifies with Chapa and settles the
  // contribution if the webhook has not landed yet, so a contributor who beats
  // the callback back to the site still sees a confirmed payment.
  const result = txRef
    ? await apiFetch<Status>(`/payments/contributions/${encodeURIComponent(txRef)}/status/`)
    : null;

  const settled = result?.ok && result.data.status === 'settled';

  return (
    <div className="shell" style={{ paddingBlock: '4rem', maxWidth: '44rem' }}>
      <div className="glass" style={{ padding: '2rem', textAlign: 'center' }}>
        <h1 style={{ fontSize: 'var(--step-4)' }}>
          {settled ? t('campaigns.thanks') : t('campaigns.pending')}
        </h1>

        {result?.ok ? (
          <>
            <p className="num" style={{ fontSize: 'var(--step-5)', marginTop: '1rem' }}>
              {birr(result.data.amount_birr, lang)}{' '}
              <span className="faint small">{t('common.birr')}</span>
            </p>
            <p className="muted small mono" style={{ marginTop: '0.4rem' }}>
              {result.data.tx_ref}
            </p>
            <Link
              href={`/campaigns/${result.data.campaign.slug}`}
              className="btn btn-primary"
              style={{ marginTop: '1.5rem' }}
            >
              {result.data.campaign.title_en}
            </Link>
          </>
        ) : (
          <Link href="/campaigns" className="btn" style={{ marginTop: '1.5rem' }}>
            {t('nav.campaigns')}
          </Link>
        )}
      </div>
    </div>
  );
}
