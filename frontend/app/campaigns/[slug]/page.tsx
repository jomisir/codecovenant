import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { ContributeForm } from '@/components/ContributeForm';
import { ProgressBar } from '@/components/ReadinessRing';
import { apiFetch, authedFetch, getToken } from '@/lib/api';
import { birr, daysUntil, integer, shortDate } from '@/lib/format';
import { bilingual, makeT } from '@/lib/i18n';
import { can, getLang, getSessionUser } from '@/lib/session';
import type { CampaignDetail } from '@/lib/types';

export const dynamic = 'force-dynamic';

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const result = await apiFetch<CampaignDetail>(`/campaigns/public/${slug}/`, { revalidate: 60 });
  return result.ok ? { title: result.data.title_en } : { title: 'Campaign' };
}

export default async function CampaignPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const [lang, user, token] = await Promise.all([getLang(), getSessionUser(), getToken()]);
  const t = makeT(lang);

  const result = token
    ? await authedFetch<CampaignDetail>(`/campaigns/${slug}/`)
    : await apiFetch<CampaignDetail>(`/campaigns/public/${slug}/`, { revalidate: 20 });

  if (!result.ok) {
    if (result.error.status === 404) notFound();
    return (
      <div className="shell" style={{ paddingBlock: '3rem' }}>
        <div className="glass" style={{ padding: '2rem' }}>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('error.generic')}</h1>
          <p className="muted">{result.error.detail}</p>
        </div>
      </div>
    );
  }

  const campaign = result.data;
  const days = daysUntil(campaign.ends_at);

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <Link href="/campaigns" className="btn btn-quiet btn-sm" style={{ marginBottom: '1rem' }}>
        ← {t('nav.campaigns')}
      </Link>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1.6fr) minmax(min(100%, 20rem), 1fr)',
          gap: '1.25rem',
          alignItems: 'start',
        }}
        className="campaign-layout"
      >
        <div className="stack" style={{ '--stack-gap': '1rem' } as React.CSSProperties}>
          <header className="glass" style={{ padding: 'clamp(1.2rem, 3vw, 1.8rem)' }}>
            <h1 style={{ fontSize: 'var(--step-5)' }}>{bilingual(lang, campaign, 'title')}</h1>
            <p style={{ marginTop: '0.5rem', fontSize: 'var(--step-3)', color: 'var(--fg-muted)' }}>
              {bilingual(lang, campaign, 'summary')}
            </p>
            <p className="small" style={{ marginTop: '0.7rem' }}>
              <Link href={`/startups/${campaign.startup_slug}`}>{campaign.startup_name}</Link>
            </p>

            {/*
              What a contribution is, and is not. Rendered on the campaign
              itself rather than buried in terms, because this is the sentence
              that keeps the platform outside the securities perimeter.
            */}
            <p
              className="small"
              style={{
                marginTop: '1rem',
                borderLeft: '2px solid var(--accent)',
                paddingLeft: '0.75rem',
                maxWidth: '64ch',
              }}
            >
              {campaign.funding_model_statement}
            </p>
          </header>

          <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)' }}>
            <h2 style={{ fontSize: 'var(--step-4)' }}>{t('campaigns.story')}</h2>
            <div style={{ marginTop: '0.7rem', whiteSpace: 'pre-wrap', maxWidth: '68ch' }}>
              {bilingual(lang, campaign, 'story')}
            </div>
          </section>

          <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)' }}>
            <h2 style={{ fontSize: 'var(--step-4)' }}>{t('campaigns.useOfFunds')}</h2>
            <pre
              className="mono"
              style={{
                marginTop: '0.7rem',
                whiteSpace: 'pre-wrap',
                fontSize: 'var(--step-1)',
                lineHeight: 1.8,
              }}
            >
              {bilingual(lang, campaign, 'use_of_funds')}
            </pre>
            <hr className="rule" />
            <h3 className="label">{t('campaigns.rewards')}</h3>
            <p style={{ marginTop: '0.4rem', whiteSpace: 'pre-wrap' }}>
              {bilingual(lang, campaign, 'delivery_commitment')}
            </p>
          </section>

          {campaign.rewards.length > 0 ? (
            <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)' }}>
              <h2 style={{ fontSize: 'var(--step-4)' }}>{t('campaigns.rewards')}</h2>
              <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.8rem' }}>
                {campaign.rewards.map((reward) => (
                  <li
                    key={reward.id}
                    style={{ padding: '0.8rem 0', borderTop: '1px solid var(--border)' }}
                  >
                    <div className="spread">
                      <strong>{bilingual(lang, reward, 'title')}</strong>
                      <span className="num">
                        {birr(reward.minimum_birr, lang)} {t('common.birr')}
                      </span>
                    </div>
                    <p className="muted small" style={{ marginTop: '0.25rem' }}>
                      {bilingual(lang, reward, 'description')}
                    </p>
                    {reward.estimated_delivery ? (
                      <p className="faint small mono" style={{ marginTop: '0.2rem' }}>
                        {shortDate(reward.estimated_delivery, lang)}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>

        {/* Sidebar: the money, and the action. */}
        <aside
          className="glass"
          style={{ padding: '1.4rem', position: 'sticky', top: '5rem' }}
        >
          <div className="num" style={{ fontSize: 'var(--step-5)', lineHeight: 1.1 }}>
            {birr(campaign.raised_birr, lang)}
          </div>
          <p className="muted small num">
            {t('campaigns.raised', { target: `${birr(campaign.target_birr, lang)} ${t('common.birr')}` })}
          </p>

          <div style={{ marginTop: '0.9rem' }}>
            <ProgressBar value={campaign.progress_pct} label={campaign.title_en} />
          </div>

          <div className="spread" style={{ marginTop: '0.7rem' }}>
            <span className="faint small num">
              {t('campaigns.contributors', { count: integer(campaign.contributor_count) })}
            </span>
            <span className="faint small num">
              {days === null ? '' : days > 0 ? t('campaigns.daysLeft', { days }) : t('campaigns.ended')}
            </span>
          </div>

          {campaign.verification ? (
            <p className="chip chip-verified" style={{ marginTop: '0.9rem' }}>
              {t('startup.verifiedBy', {
                name: campaign.verification.verified_by,
                date: shortDate(campaign.verification.verified_at, lang),
              })}
            </p>
          ) : null}

          <hr className="rule" />

          {campaign.is_open_for_contributions ? (
            can(user, 'contribution.create') ? (
              <ContributeForm campaign={campaign} lang={lang} />
            ) : (
              <Link href="/signin" className="btn btn-primary" style={{ width: '100%' }}>
                {t('nav.signIn')}
              </Link>
            )
          ) : (
            <p className="muted small">{t('campaigns.ended')}</p>
          )}

          {/* Held balance and payout details are for the company and the
              platform team only — the serializer returns null otherwise. */}
          {campaign.held_balance_birr !== null ? (
            <div className="glass-inset" style={{ padding: '0.8rem', marginTop: '1rem' }}>
              <div className="label">Held by the platform</div>
              <div className="num" style={{ fontSize: 'var(--step-3)' }}>
                {birr(campaign.held_balance_birr, lang)} {t('common.birr')}
              </div>
              {campaign.payout_account ? (
                <p className="faint small mono" style={{ marginTop: '0.35rem' }}>
                  {campaign.payout_account.account_name} · {campaign.payout_account.account_masked}
                </p>
              ) : null}
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  );
}
