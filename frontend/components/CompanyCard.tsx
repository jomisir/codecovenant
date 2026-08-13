/**
 * A company in the discovery column.
 *
 * Wide and horizontal, not a tile in a grid. A grid says "browse products";
 * a single scrolling column says "read each one", which is the behaviour the
 * product wants from an investor.
 *
 * The readiness ring is the loudest element on the card, on purpose.
 */

import Link from 'next/link';

import { birrCompact, integer } from '@/lib/format';
import { bilingual, type Lang, type T } from '@/lib/i18n';
import type { StartupCard } from '@/lib/types';

import { ReadinessRing } from './ReadinessRing';
import { VerificationBadge } from './VerificationBadge';

export function CompanyCard({
  company,
  t,
  lang,
  index = 0,
}: {
  company: StartupCard;
  t: T;
  lang: Lang;
  index?: number;
}) {
  const name = lang === 'am' && company.name_am ? company.name_am : company.name_en;
  const alt = lang === 'am' ? company.name_en : company.name_am;

  return (
    <article
      className="glass rise"
      style={{ animationDelay: `${Math.min(index, 8) * 0.04}s` }}
    >
      <Link
        href={`/startups/${company.slug}`}
        style={{
          display: 'grid',
          gridTemplateColumns: 'auto minmax(0, 1fr) auto',
          gap: 'clamp(0.9rem, 3vw, 1.5rem)',
          alignItems: 'center',
          padding: 'clamp(1rem, 3vw, 1.35rem)',
          textDecoration: 'none',
        }}
        className="company-card-link"
      >
        <ReadinessRing value={company.readiness_score} label={t('card.readiness')} size={68} />

        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: '0.5rem' }}>
            <h3 style={{ fontSize: 'var(--step-3)' }}>{name}</h3>
            {alt ? (
              <span
                className="muted"
                style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--step-1)' }}
              >
                {alt}
              </span>
            ) : null}
          </div>

          <p className="muted" style={{ marginTop: '0.3rem', fontSize: 'var(--step-1)' }}>
            {bilingual(lang, company, 'tagline')}
          </p>

          <div className="row" style={{ marginTop: '0.65rem', gap: '0.4rem' }}>
            {company.sector ? (
              <span className="chip">{bilingual(lang, company.sector, 'name')}</span>
            ) : null}
            <span className="chip">{company.stage_label}</span>
            {company.region ? (
              <span className="chip">{bilingual(lang, company.region, 'name')}</span>
            ) : null}
            <VerificationBadge verification={company.verification} t={t} lang={lang} compact />
            {company.active_campaign ? (
              <span className="chip chip-verified">{t('card.raising')}</span>
            ) : null}
          </div>
        </div>

        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'flex-end',
            gap: '0.5rem',
            flex: 'none',
          }}
        >
          <div style={{ textAlign: 'right' }}>
            <div className="label">{t('card.capitalSought')}</div>
            <div className="num" style={{ fontSize: 'var(--step-4)', lineHeight: 1.1 }}>
              {company.capital_sought_birr ? (
                birrCompact(company.capital_sought_birr)
              ) : (
                <span className="gap" style={{ fontSize: 'var(--step-1)' }}>
                  {t('card.notStated')}
                </span>
              )}
            </div>
            {company.capital_sought_birr ? (
              <div className="faint small mono">{t('common.birr')}</div>
            ) : null}
          </div>

          <div className="row" style={{ gap: '0.35rem', justifyContent: 'flex-end' }}>
            <span className="chip" title={t('startup.signalMeaning')}>
              <SignalIcon />
              <span className="num">{integer(company.signal_count)}</span>
            </span>
          </div>
        </div>
      </Link>
    </article>
  );
}

function SignalIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M8 2.2 9.85 6.1l4.15.5-3 2.9.77 4.1L8 11.7l-3.77 1.9L5 9.5 2 6.6l4.15-.5z"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
    </svg>
  );
}
