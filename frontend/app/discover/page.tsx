import type { Metadata } from 'next';
import { Suspense } from 'react';

import { CompanyCard } from '@/components/CompanyCard';
import { Filters } from '@/components/Filters';
import { SortControl } from '@/components/SortControl';
import { apiFetch, authedFetch, getToken, type Paginated } from '@/lib/api';
import { integer } from '@/lib/format';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';
import type { Region, Sector, StartupCard } from '@/lib/types';

export const metadata: Metadata = { title: 'Discover' };
export const dynamic = 'force-dynamic';

const FILTER_KEYS = [
  'sector', 'stage', 'region', 'capital_min', 'capital_max',
  'readiness_min', 'verified_only', 'crowdfunding', 'q', 'sort', 'page',
];

export default async function DiscoverPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const lang = await getLang();
  const t = makeT(lang);

  const query = new URLSearchParams();
  for (const key of FILTER_KEYS) {
    const value = params[key];
    if (typeof value === 'string' && value) query.set(key, value);
  }
  query.set('page_size', '20');

  // Signed-in investors get the personalised list (it marks what they have
  // already signalled or saved); everyone else gets the public one.
  const token = await getToken();
  const path = token ? `/startups/?${query}` : `/startups/public/?${query}`;
  const listing = token
    ? await authedFetch<Paginated<StartupCard>>(path)
    : await apiFetch<Paginated<StartupCard>>(path, { revalidate: 30 });

  const [sectorsResult, regionsResult] = await Promise.all([
    apiFetch<Sector[]>('/catalog/sectors/', { revalidate: 3600 }),
    apiFetch<Region[]>('/catalog/regions/', { revalidate: 3600 }),
  ]);

  const companies = listing.ok ? listing.data.results : [];
  const count = listing.ok ? listing.data.count : 0;

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <div className="spread" style={{ marginBottom: '1.25rem' }}>
        <div>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('discover.title')}</h1>
          <p className="muted small num" style={{ marginTop: '0.2rem' }}>
            {t('discover.count', { count: integer(count) })}
          </p>
        </div>
        <Suspense fallback={null}>
          <SortControl lang={lang} />
        </Suspense>
      </div>

      <div className="discover-layout">
        <Suspense fallback={<div className="glass" style={{ padding: '1.2rem', minHeight: 320 }} />}>
          <Filters
            sectors={sectorsResult.ok ? sectorsResult.data : []}
            regions={regionsResult.ok ? regionsResult.data : []}
            lang={lang}
          />
        </Suspense>

        <div className="stack" style={{ '--stack-gap': '0.85rem' } as React.CSSProperties}>
          {!listing.ok ? (
            <div className="glass" style={{ padding: '2rem' }}>
              <h2 style={{ fontSize: 'var(--step-3)' }}>{t('error.generic')}</h2>
              <p className="muted" style={{ marginTop: '0.5rem' }}>
                {listing.error.detail}
              </p>
            </div>
          ) : companies.length === 0 ? (
            /* Not an apology — it says what to do next. */
            <div className="glass" style={{ padding: '2.5rem', textAlign: 'center' }}>
              <h2 style={{ fontSize: 'var(--step-3)' }}>{t('discover.empty.title')}</h2>
              <p className="muted" style={{ marginTop: '0.5rem' }}>
                {t('discover.empty.body')}
              </p>
            </div>
          ) : (
            companies.map((company, index) => (
              <CompanyCard
                key={company.slug}
                company={company}
                t={t}
                lang={lang}
                index={index}
              />
            ))
          )}
        </div>
      </div>
    </div>
  );
}
