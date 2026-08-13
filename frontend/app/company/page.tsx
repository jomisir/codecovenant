import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { ReadinessRing } from '@/components/ReadinessRing';
import { SubmitForReview } from '@/components/SubmitForReview';
import { authedFetch } from '@/lib/api';
import { makeT } from '@/lib/i18n';
import { getLang, getSessionUser } from '@/lib/session';
import type { RuleReport, StartupCard } from '@/lib/types';

export const metadata: Metadata = { title: 'Your company' };
export const dynamic = 'force-dynamic';

type Assessment = {
  startup: { slug: string; name_en: string; readiness_score: number; status: string };
  readiness: RuleReport;
  publication: RuleReport;
  risk: RuleReport;
};

/**
 * The founder's single screen.
 *
 * One job: show what is missing and what completing it unlocks, framed as the
 * interviewed founders' actual problem rather than as a progress bar.
 *
 * The checklist is an ordered list, and it is the one place ordinal numbering
 * is legitimate on this platform — completing disclosure genuinely is a
 * sequence, ordered by how many points each item is worth.
 */
export default async function CompanyPage() {
  const [lang, user] = await Promise.all([getLang(), getSessionUser()]);
  if (!user) redirect('/signin');
  const t = makeT(lang);

  const mine = await authedFetch<StartupCard[]>('/startups/mine/');
  const companies = mine.ok ? mine.data : [];

  if (companies.length === 0) {
    return (
      <div className="shell" style={{ paddingBlock: '3rem' }}>
        <div className="glass" style={{ padding: '2rem' }}>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('founder.title')}</h1>
          <p className="muted" style={{ marginTop: '0.6rem' }}>
            No company is attached to your account yet.
          </p>
        </div>
      </div>
    );
  }

  const company = companies[0];
  const assessment = await authedFetch<Assessment>(`/rules/startups/${company.slug}/`);

  if (!assessment.ok) {
    return (
      <div className="shell" style={{ paddingBlock: '3rem' }}>
        <div className="glass" style={{ padding: '2rem' }}>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('error.generic')}</h1>
          <p className="muted">{assessment.error.detail}</p>
        </div>
      </div>
    );
  }

  const { readiness, publication } = assessment.data;
  const missing = readiness.missing;

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <header className="glass" style={{ padding: 'clamp(1.2rem, 3vw, 1.8rem)' }}>
        <div className="spread">
          <div>
            <h1 style={{ fontSize: 'var(--step-4)' }}>{company.name_en}</h1>
            <p className="muted small" style={{ marginTop: '0.3rem' }}>
              {t('founder.status')}: <span className="chip">{company.slug}</span>
            </p>
          </div>
          <ReadinessRing
            value={readiness.score}
            label={t('founder.readiness')}
            size={92}
          />
        </div>

        <div className="row" style={{ marginTop: '1.2rem', gap: '0.6rem' }}>
          <Link href={`/startups/${company.slug}`} className="btn btn-quiet">
            View public profile
          </Link>
          <SubmitForReview
            slug={company.slug}
            label={t('founder.submit')}
            pendingLabel={t('founder.submitting')}
            disabled={!publication.allowed}
          />
        </div>

        {!publication.allowed ? (
          <div className="glass-inset" style={{ padding: '1rem', marginTop: '1rem' }}>
            <strong className="small">{t('founder.blocked')}</strong>
            <ul style={{ margin: '0.5rem 0 0 1.1rem', padding: 0 }}>
              {publication.blockers.map((blocker) => (
                <li key={blocker.rule_id} className="small" style={{ color: 'var(--alert)' }}>
                  {lang === 'am' ? blocker.message_am : blocker.message_en}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </header>

      {/* Group breakdown — where the points are, and where they are not. */}
      <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>{t('founder.readiness')}</h2>
        <div style={{ marginTop: '0.9rem' }}>
          {Object.entries(readiness.groups).map(([group, bucket]) => (
            <div
              key={group}
              style={{
                display: 'grid',
                gridTemplateColumns: 'minmax(8rem, 14rem) minmax(0, 1fr) auto',
                gap: '0.75rem',
                alignItems: 'center',
                padding: '0.5rem 0',
                borderTop: '1px solid var(--border)',
              }}
            >
              <span className="small">{group}</span>
              <div
                style={{
                  height: 6,
                  borderRadius: 999,
                  background: 'var(--alert-soft)',
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    width: `${bucket.pct}%`,
                    height: '100%',
                    background: 'var(--accent)',
                    borderRadius: 999,
                  }}
                />
              </div>
              <span className="num small">
                {bucket.points}/{bucket.max_points}
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* The checklist. Ordered, because completing it genuinely is a sequence. */}
      <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>{t('founder.checklistTitle')}</h2>
        <p className="muted small" style={{ marginTop: '0.4rem', maxWidth: '62ch' }}>
          {t('founder.checklistLede')}
        </p>

        {missing.length === 0 ? (
          <p className="chip chip-verified" style={{ marginTop: '1rem' }}>
            {t('founder.complete')}
          </p>
        ) : (
          <ol style={{ marginTop: '1rem', paddingLeft: '1.3rem' }}>
            {missing.map((item) => (
              <li key={item.rule_id} style={{ padding: '0.7rem 0' }}>
                <div className="spread" style={{ alignItems: 'baseline' }}>
                  <strong>{lang === 'am' ? item.message_am : item.message_en}</strong>
                  {item.max_points > 0 ? (
                    <span className="chip num">
                      {t('founder.points', { points: item.max_points })}
                    </span>
                  ) : null}
                </div>
                <p className="muted small" style={{ marginTop: '0.25rem', maxWidth: '62ch' }}>
                  {lang === 'am' ? item.remedy_am : item.remedy_en}
                </p>
                {item.unlocks_en ? (
                  <p
                    className="small"
                    style={{ marginTop: '0.25rem', color: 'var(--accent)', maxWidth: '62ch' }}
                  >
                    {item.unlocks_en}
                  </p>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
