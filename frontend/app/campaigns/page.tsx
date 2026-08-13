import type { Metadata } from 'next';
import Link from 'next/link';

import { ProgressBar } from '@/components/ReadinessRing';
import { apiFetch, type Paginated } from '@/lib/api';
import { birr, daysUntil, integer } from '@/lib/format';
import { bilingual, makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';
import type { CampaignCard } from '@/lib/types';

export const metadata: Metadata = { title: 'Community campaigns' };
export const dynamic = 'force-dynamic';

export default async function CampaignsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const lang = await getLang();
  const t = makeT(lang);

  const sort = typeof params.sort === 'string' ? params.sort : 'need';
  const listing = await apiFetch<Paginated<CampaignCard>>(
    `/campaigns/public/?sort=${encodeURIComponent(sort)}&page_size=24`,
    { revalidate: 20 },
  );
  const campaigns = listing.ok ? listing.data.results : [];

  const sorts = [
    { value: 'need', label: t('campaigns.sort.need') },
    { value: 'ending', label: t('campaigns.sort.ending') },
    { value: 'progress', label: t('campaigns.sort.progress') },
    { value: 'recent', label: t('campaigns.sort.recent') },
  ];

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <header style={{ maxWidth: '62ch' }}>
        <h1 style={{ fontSize: 'var(--step-4)' }}>{t('campaigns.title')}</h1>
        <p className="muted" style={{ marginTop: '0.5rem' }}>{t('campaigns.lede')}</p>
      </header>

      <nav className="row" style={{ marginTop: '1.2rem', gap: '0.4rem' }} aria-label={t('discover.sort')}>
        {sorts.map((option) => (
          <Link
            key={option.value}
            href={`/campaigns?sort=${option.value}`}
            className={option.value === sort ? 'btn btn-primary btn-sm' : 'btn btn-quiet btn-sm'}
          >
            {option.label}
          </Link>
        ))}
      </nav>

      {/*
        What the default sort means, said plainly. The need index moves campaigns
        up the page and does nothing else — it never moves anybody's money.
      */}
      <p
        className="muted small"
        style={{
          marginTop: '0.9rem',
          borderLeft: '2px solid var(--accent)',
          paddingLeft: '0.75rem',
          maxWidth: '68ch',
        }}
      >
        {t('campaigns.needMeaning')}
      </p>

      <div
        style={{
          marginTop: '1.5rem',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 21rem), 1fr))',
          gap: '1rem',
        }}
      >
        {campaigns.length === 0 ? (
          <div className="glass" style={{ padding: '2.5rem', textAlign: 'center' }}>
            <p className="muted">{t('campaigns.empty')}</p>
          </div>
        ) : (
          campaigns.map((campaign, index) => {
            const days = daysUntil(campaign.ends_at);
            return (
              <article
                key={campaign.slug}
                className="glass rise"
                style={{ animationDelay: `${Math.min(index, 8) * 0.04}s` }}
              >
                <Link
                  href={`/campaigns/${campaign.slug}`}
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.7rem',
                    padding: '1.25rem',
                    textDecoration: 'none',
                    height: '100%',
                  }}
                >
                  <div className="row" style={{ gap: '0.4rem' }}>
                    {campaign.sector ? <span className="chip">{campaign.sector}</span> : null}
                    {campaign.region ? <span className="chip">{campaign.region}</span> : null}
                    {campaign.need_index >= 60 ? (
                      <span className="chip chip-verified" title={t('campaigns.needMeaning')}>
                        {t('campaigns.needIndex')} <span className="num">{campaign.need_index}</span>
                      </span>
                    ) : null}
                  </div>

                  <h2 style={{ fontSize: 'var(--step-3)' }}>
                    {bilingual(lang, campaign, 'title')}
                  </h2>
                  <p className="muted small" style={{ flex: 1 }}>
                    {bilingual(lang, campaign, 'summary')}
                  </p>
                  <p className="faint small">{campaign.startup_name}</p>

                  <ProgressBar value={campaign.progress_pct} label={campaign.title_en} />

                  <div className="spread" style={{ gap: '0.5rem' }}>
                    <span className="num small">
                      <strong>{birr(campaign.raised_birr, lang)}</strong>{' '}
                      <span className="muted">
                        {t('campaigns.raised', { target: birr(campaign.target_birr, lang) })}
                      </span>
                    </span>
                    <span className="faint small num">
                      {days === null
                        ? ''
                        : days > 0
                          ? t('campaigns.daysLeft', { days })
                          : t('campaigns.ended')}
                    </span>
                  </div>
                  <p className="faint small num">
                    {t('campaigns.contributors', { count: integer(campaign.contributor_count) })}
                  </p>
                </Link>
              </article>
            );
          })
        )}
      </div>
    </div>
  );
}
