import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { IntroRespond } from '@/components/IntroRespond';
import { ReadinessRing } from '@/components/ReadinessRing';
import { authedFetch } from '@/lib/api';
import { shortDate } from '@/lib/format';
import { bilingual, makeT, type Lang, type T } from '@/lib/i18n';
import { getLang, getSessionUser } from '@/lib/session';
import type { IntroRequest, StartupCard } from '@/lib/types';

export const metadata: Metadata = { title: 'Watchlist' };
export const dynamic = 'force-dynamic';

type WatchItem = { id: string; note: string; created_at: string; startup: StartupCard };
type Inbox = { sent: IntroRequest[]; received: IntroRequest[] };

export default async function WatchlistPage() {
  const [lang, user] = await Promise.all([getLang(), getSessionUser()]);
  if (!user) redirect('/signin');
  const t = makeT(lang);

  const [watchResult, inboxResult] = await Promise.all([
    authedFetch<WatchItem[]>('/investors/watchlist/'),
    authedFetch<Inbox[]>('/intros/inbox/'),
  ]);

  const watched = watchResult.ok ? watchResult.data : [];
  // The inbox viewset returns a single-item list from its `list` action.
  const inbox: Inbox = inboxResult.ok
    ? (Array.isArray(inboxResult.data) ? inboxResult.data[0] : inboxResult.data) ?? { sent: [], received: [] }
    : { sent: [], received: [] };

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <h1 style={{ fontSize: 'var(--step-4)' }}>{t('watchlist.title')}</h1>

      <section style={{ marginTop: '1.25rem' }}>
        {watched.length === 0 ? (
          <div className="glass" style={{ padding: '2rem' }}>
            <p className="muted">{t('watchlist.empty')}</p>
            <Link href="/discover" className="btn btn-primary btn-sm" style={{ marginTop: '0.8rem' }}>
              {t('nav.discover')}
            </Link>
          </div>
        ) : (
          <div className="stack" style={{ '--stack-gap': '0.7rem' } as React.CSSProperties}>
            {watched.map((item) => (
              <Link
                key={item.id}
                href={`/startups/${item.startup.slug}`}
                className="glass"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '1rem',
                  padding: '1rem 1.2rem',
                  textDecoration: 'none',
                }}
              >
                <ReadinessRing value={item.startup.readiness_score} size={52} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <strong style={{ fontFamily: 'var(--font-display)' }}>
                    {item.startup.name_en}
                  </strong>
                  <p className="muted small">{bilingual(lang, item.startup, 'tagline')}</p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      <IntroSection
        title={t('watchlist.introsSent')}
        intros={inbox.sent}
        t={t}
        lang={lang}
        respondable={false}
      />
      <IntroSection
        title={t('watchlist.introsReceived')}
        intros={inbox.received}
        t={t}
        lang={lang}
        respondable
      />
    </div>
  );
}

function IntroSection({
  title,
  intros,
  t,
  lang,
  respondable,
}: {
  title: string;
  intros: IntroRequest[];
  t: T;
  lang: Lang;
  respondable: boolean;
}) {
  if (!intros || intros.length === 0) {
    return (
      <section style={{ marginTop: '2rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>{title}</h2>
        <p className="muted small" style={{ marginTop: '0.5rem' }}>{t('watchlist.noIntros')}</p>
      </section>
    );
  }

  return (
    <section style={{ marginTop: '2rem' }}>
      <h2 style={{ fontSize: 'var(--step-3)' }}>{title}</h2>
      <div
        className="stack"
        style={{ '--stack-gap': '0.7rem', marginTop: '0.8rem' } as React.CSSProperties}
      >
        {intros.map((intro) => (
          <article key={intro.id} className="glass" style={{ padding: '1.1rem 1.3rem' }}>
            <div className="spread">
              <strong>{respondable ? intro.investor.display_name : intro.startup_name}</strong>
              <span
                className={
                  intro.status === 'accepted'
                    ? 'chip chip-verified'
                    : intro.status === 'declined'
                      ? 'chip chip-alert'
                      : 'chip'
                }
              >
                {t(`watchlist.status.${intro.status}`)}
              </span>
            </div>

            <p className="muted small" style={{ marginTop: '0.5rem', whiteSpace: 'pre-wrap' }}>
              {intro.message}
            </p>
            <p className="faint small mono" style={{ marginTop: '0.35rem' }}>
              {shortDate(intro.created_at, lang)}
            </p>

            {/* Contact details appear on both sides at the same moment, and only
                once the company has accepted. */}
            {intro.contact ? (
              <div className="glass-inset" style={{ padding: '0.8rem', marginTop: '0.7rem' }}>
                <div className="label">{t('startup.contact')}</div>
                <p className="mono small" style={{ marginTop: '0.3rem' }}>
                  {intro.contact.contact_name}
                  {intro.contact.email ? ` · ${intro.contact.email}` : ''}
                  {intro.contact.phone ? ` · ${intro.contact.phone}` : ''}
                </p>
              </div>
            ) : null}

            {respondable && intro.status === 'pending' ? (
              <IntroRespond
                introId={intro.id}
                acceptLabel={t('watchlist.accept')}
                declineLabel={t('watchlist.decline')}
              />
            ) : null}
          </article>
        ))}
      </div>
    </section>
  );
}
