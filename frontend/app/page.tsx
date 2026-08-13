import Link from 'next/link';

import { Pour } from '@/components/Pour';
import { ReadinessRing } from '@/components/ReadinessRing';
import { apiFetch, type Paginated } from '@/lib/api';
import { birrCompact } from '@/lib/format';
import { bilingual, makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';
import type { StartupCard } from '@/lib/types';

export default async function HomePage() {
  const lang = await getLang();
  const t = makeT(lang);

  // Published companies are public, so the landing page needs no session.
  const featured = await apiFetch<Paginated<StartupCard>>(
    '/startups/public/?sort=readiness&page_size=3',
    { revalidate: 60 },
  );
  const companies = featured.ok ? featured.data.results : [];

  const findings = [
    { title: t('home.finding1Title'), body: t('home.finding1Body') },
    { title: t('home.finding2Title'), body: t('home.finding2Body') },
    { title: t('home.finding3Title'), body: t('home.finding3Body') },
  ];

  return (
    <div className="shell" style={{ paddingBlock: 'clamp(2rem, 7vw, 4.5rem)' }}>
      <section
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1.35fr) minmax(0, 1fr)',
          gap: 'clamp(1.5rem, 5vw, 3.5rem)',
          alignItems: 'center',
        }}
        className="hero"
      >
        <div className="stack" style={{ '--stack-gap': '1.25rem' } as React.CSSProperties}>
          <p className="label">{t('brand.tagline')}</p>
          <h1 style={{ maxWidth: '18ch' }}>{t('home.lede')}</h1>
          <p style={{ maxWidth: '54ch', fontSize: 'var(--step-3)', color: 'var(--fg-muted)' }}>
            {t('home.body')}
          </p>
          <div className="row">
            <Link href="/discover" className="btn btn-primary">
              {t('home.ctaInvestor')}
            </Link>
            <Link href="/signup?role=startup" className="btn">
              {t('home.ctaFounder')}
            </Link>
          </div>
          <p className="faint small">{t('home.research')}</p>
        </div>

        <div style={{ display: 'grid', placeItems: 'center' }}>
          <Pour size={168} />
        </div>
      </section>

      {/* The three research findings the interface has to answer. */}
      <section
        style={{
          marginTop: 'clamp(2.5rem, 8vw, 5rem)',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 17rem), 1fr))',
          gap: '1rem',
        }}
      >
        {findings.map((finding, index) => (
          <article
            key={finding.title}
            className="glass rise"
            style={{ padding: '1.4rem', animationDelay: `${0.05 * index}s` }}
          >
            <h3 style={{ fontSize: 'var(--step-3)' }}>{finding.title}</h3>
            <p className="muted" style={{ marginTop: '0.6rem', fontSize: 'var(--step-1)' }}>
              {finding.body}
            </p>
          </article>
        ))}
      </section>

      {companies.length > 0 ? (
        <section style={{ marginTop: 'clamp(2.5rem, 8vw, 5rem)' }}>
          <div className="spread" style={{ marginBottom: '1rem' }}>
            <h2>{t('discover.title')}</h2>
            <Link href="/discover" className="btn btn-quiet btn-sm">
              {t('home.ctaInvestor')} →
            </Link>
          </div>

          <div className="stack" style={{ '--stack-gap': '0.85rem' } as React.CSSProperties}>
            {companies.map((company) => (
              <Link
                key={company.slug}
                href={`/startups/${company.slug}`}
                className="glass"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '1.2rem',
                  padding: '1.1rem 1.3rem',
                  textDecoration: 'none',
                }}
              >
                <ReadinessRing value={company.readiness_score} size={56} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="row" style={{ gap: '0.5rem' }}>
                    <strong style={{ fontFamily: 'var(--font-display)' }}>
                      {company.name_en}
                    </strong>
                    {company.name_am ? (
                      <span className="muted small" style={{ fontFamily: 'var(--font-display)' }}>
                        {company.name_am}
                      </span>
                    ) : null}
                  </div>
                  <p
                    className="muted small"
                    style={{
                      marginTop: '0.2rem',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {bilingual(lang, company, 'tagline')}
                  </p>
                </div>
                <div style={{ textAlign: 'right', flex: 'none' }}>
                  <div className="label">{t('card.capitalSought')}</div>
                  <div className="num" style={{ fontSize: 'var(--step-3)' }}>
                    {company.capital_sought_birr
                      ? birrCompact(company.capital_sought_birr)
                      : '—'}
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
