import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { DisclosureTable } from '@/components/DisclosureTable';
import { ProgressBar, ReadinessRing } from '@/components/ReadinessRing';
import { IntroForm, SignalButton, WatchButton } from '@/components/StartupActions';
import { VerificationBadge } from '@/components/VerificationBadge';
import { apiFetch, authedFetch, getToken } from '@/lib/api';
import { birr, integer, shortDate } from '@/lib/format';
import { bilingual, makeT } from '@/lib/i18n';
import { can, getLang, getSessionUser } from '@/lib/session';
import type { StartupDetail } from '@/lib/types';

export const dynamic = 'force-dynamic';

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const result = await apiFetch<StartupDetail>(`/startups/public/${slug}/`, { revalidate: 60 });
  if (!result.ok) return { title: 'Company' };
  return {
    title: result.data.name_en,
    description: result.data.tagline_en || undefined,
  };
}

export default async function StartupPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const [lang, user, token] = await Promise.all([getLang(), getSessionUser(), getToken()]);
  const t = makeT(lang);

  const result = token
    ? await authedFetch<StartupDetail>(`/startups/${slug}/`)
    : await apiFetch<StartupDetail>(`/startups/public/${slug}/`, { revalidate: 30 });

  if (!result.ok) {
    if (result.error.status === 404) notFound();
    return (
      <div className="shell" style={{ paddingBlock: '3rem' }}>
        <div className="glass" style={{ padding: '2rem' }}>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('error.generic')}</h1>
          <p className="muted" style={{ marginTop: '0.5rem' }}>{result.error.detail}</p>
        </div>
      </div>
    );
  }

  const company = result.data;
  const name = lang === 'am' && company.name_am ? company.name_am : company.name_en;
  const alt = lang === 'am' ? company.name_en : company.name_am;
  const isInvestor = user?.role === 'investor';

  // An investor cannot request an introduction before attesting to professional
  // investor status (PRD §7.1 — no public retail solicitation). Check it here so
  // the button can explain itself instead of failing on submit.
  let needsAttestation = false;
  if (isInvestor) {
    const profile = await authedFetch<{ is_accredited: boolean }>('/investors/me/');
    needsAttestation = !(profile.ok && profile.data.is_accredited);
  }

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <Link href="/discover" className="btn btn-quiet btn-sm" style={{ marginBottom: '1rem' }}>
        ← {t('nav.discover')}
      </Link>

      {/* 1. Header */}
      <header className="glass" style={{ padding: 'clamp(1.2rem, 3vw, 1.8rem)' }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) auto',
            gap: '1.5rem',
            alignItems: 'start',
          }}
          className="profile-header"
        >
          <div>
            <div className="row" style={{ gap: '0.6rem' }}>
              <h1 style={{ fontSize: 'var(--step-5)' }}>{name}</h1>
              {alt ? (
                <span
                  className="muted"
                  style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--step-3)' }}
                >
                  {alt}
                </span>
              ) : null}
            </div>
            <p style={{ marginTop: '0.5rem', fontSize: 'var(--step-3)', color: 'var(--fg-muted)' }}>
              {bilingual(lang, company, 'tagline')}
            </p>

            <div className="row" style={{ marginTop: '0.9rem', gap: '0.4rem' }}>
              {company.sector ? (
                <span className="chip">{bilingual(lang, company.sector, 'name')}</span>
              ) : null}
              <span className="chip">{company.stage_label}</span>
              {company.region ? (
                <span className="chip">{bilingual(lang, company.region, 'name')}</span>
              ) : null}
              {company.founded_year ? (
                <span className="chip num">{company.founded_year}</span>
              ) : null}
              <VerificationBadge verification={company.verification} t={t} lang={lang} />
            </div>
          </div>

          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', flex: 'none' }}>
            <ReadinessRing value={company.readiness_score} label={t('card.readiness')} size={84} />
          </div>
        </div>

        <div className="row" style={{ marginTop: '1.2rem', gap: '0.6rem' }}>
          {isInvestor ? (
            <>
              <IntroForm
                slug={company.slug}
                introState={company.intro_state}
                canRequest={company.intro_state?.can_request ?? true}
                needsAttestation={needsAttestation}
                lang={lang}
              />
              <WatchButton slug={company.slug} initial={company.is_watched} lang={lang} />
            </>
          ) : null}
          {can(user, 'signal.cast') ? (
            <SignalButton
              slug={company.slug}
              initial={company.has_signalled}
              count={company.signal_count}
              lang={lang}
            />
          ) : (
            <span className="chip">
              {t('card.signal')} <span className="num">{integer(company.signal_count)}</span>
            </span>
          )}
        </div>
      </header>

      {/* 2. The ask — mono, large */}
      <section
        className="glass"
        style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}
      >
        <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.theAsk')}</h2>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 12rem), 1fr))',
            gap: '1.25rem',
            marginTop: '1rem',
          }}
        >
          <Figure label={t('card.capitalSought')}>
            {company.capital_sought_birr ? (
              <>
                <span className="num" style={{ fontSize: 'var(--step-5)' }}>
                  {birr(company.capital_sought_birr, lang)}
                </span>
                <span className="faint mono small"> {t('common.birr')}</span>
              </>
            ) : (
              <span className="gap-chip">{t('startup.notProvided')}</span>
            )}
          </Figure>
          <Figure label={t('startup.teamSize')}>
            {company.team_size ? (
              <span className="num" style={{ fontSize: 'var(--step-4)' }}>
                {integer(company.team_size)}
              </span>
            ) : (
              <span className="gap-chip">{t('startup.notProvided')}</span>
            )}
          </Figure>
          <Figure label={t('startup.stage')}>
            <span style={{ fontSize: 'var(--step-3)' }}>{company.stage_label}</span>
          </Figure>
        </div>

        <div style={{ marginTop: '1.4rem' }}>
          <h3 className="label">{t('startup.useOfFunds')}</h3>
          {bilingual(lang, company, 'use_of_funds') ? (
            <p style={{ marginTop: '0.4rem', whiteSpace: 'pre-wrap', maxWidth: '68ch' }}>
              {bilingual(lang, company, 'use_of_funds')}
            </p>
          ) : (
            <p style={{ marginTop: '0.4rem' }}>
              <span className="gap-chip">{t('startup.notProvided')}</span>
            </p>
          )}
        </div>

        {company.active_campaign ? (
          <div className="glass-inset" style={{ padding: '1rem', marginTop: '1.4rem' }}>
            <div className="spread">
              <strong>{t('card.raising')}</strong>
              <Link
                href={`/campaigns/${company.active_campaign.slug}`}
                className="btn btn-primary btn-sm"
              >
                {t('campaigns.contribute')}
              </Link>
            </div>
            <div style={{ marginTop: '0.7rem' }}>
              <ProgressBar value={company.active_campaign.progress_pct} />
            </div>
            <p className="num small muted" style={{ marginTop: '0.4rem' }}>
              {birr(company.active_campaign.raised_birr, lang)}{' '}
              {t('campaigns.raised', {
                target: birr(company.active_campaign.target_birr, lang),
              })}
            </p>
          </div>
        ) : null}
      </section>

      {/* 3. Standardised disclosure */}
      <div style={{ marginTop: '1rem' }}>
        <DisclosureTable rows={company.disclosure} t={t} lang={lang} />
      </div>

      {/* 4. Documents */}
      <section
        className="glass"
        style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}
      >
        <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.documents')}</h2>
        <p className="muted small" style={{ marginTop: '0.4rem', maxWidth: '62ch' }}>
          {t('startup.documentsNote')}
        </p>
        {company.documents.length === 0 ? (
          <p style={{ marginTop: '0.9rem' }}>
            <span className="gap-chip">{t('startup.notProvided')}</span>
          </p>
        ) : (
          <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.9rem' }}>
            {company.documents.map((document) => (
              <li
                key={document.id}
                className="spread"
                style={{ padding: '0.65rem 0', borderTop: '1px solid var(--border)' }}
              >
                <span>{document.doc_type_label}</span>
                <span className="row" style={{ gap: '0.4rem' }}>
                  <VerificationBadge
                    verification={document.verification}
                    t={t}
                    lang={lang}
                    compact
                  />
                  {document.access !== 'request' ? (
                    <a
                      className="btn btn-quiet btn-sm"
                      href={`/api/proxy/startups/documents/${document.id}/download`}
                    >
                      ↓
                    </a>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* 5. Team */}
      <section
        className="glass"
        style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}
      >
        <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.team')}</h2>
        {company.team_members.length === 0 ? (
          <p style={{ marginTop: '0.9rem' }}>
            <span className="gap-chip">{t('startup.notProvided')}</span>
          </p>
        ) : (
          <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.9rem' }}>
            {company.team_members.map((member) => (
              <li
                key={member.id}
                style={{ padding: '0.65rem 0', borderTop: '1px solid var(--border)' }}
              >
                <strong>{member.full_name}</strong>
                <span className="muted small"> — {member.role_title}</span>
                {member.is_founder ? <span className="chip" style={{ marginLeft: '0.5rem' }}>Founder</span> : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* 6. Community signal, with what it does and does not mean */}
      <section
        className="glass"
        style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}
      >
        <div className="spread">
          <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.signal')}</h2>
          <span className="num" style={{ fontSize: 'var(--step-4)' }}>
            {integer(company.signal_count)}
          </span>
        </div>
        <p className="muted small" style={{ marginTop: '0.4rem', maxWidth: '62ch' }}>
          {t('startup.signalMeaning')}
        </p>
      </section>

      {/* 7. Contact — only ever through an accepted introduction */}
      <section
        className="glass"
        style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1rem' }}
      >
        <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.contact')}</h2>
        {company.contact ? (
          <dl style={{ marginTop: '0.8rem' }}>
            <Row label={t('auth.fullName')} value={company.contact.contact_name} />
            <Row label={t('auth.email')} value={company.contact.email} mono />
            <Row label={t('auth.phone')} value={company.contact.phone} mono />
            {company.contact.website ? (
              <Row label={t('startup.website')} value={company.contact.website} />
            ) : null}
          </dl>
        ) : (
          <p className="muted small" style={{ marginTop: '0.5rem', maxWidth: '58ch' }}>
            {t('startup.contactLocked')}
          </p>
        )}
        <p
          className="muted small"
          style={{
            marginTop: '1rem',
            borderLeft: '2px solid var(--accent)',
            paddingLeft: '0.75rem',
            maxWidth: '62ch',
          }}
        >
          {t('intro.boundary')}
        </p>
      </section>

      {company.published_at ? (
        <p className="faint small" style={{ marginTop: '1rem', textAlign: 'right' }}>
          {shortDate(company.published_at, lang)}
        </p>
      ) : null}
    </div>
  );
}

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div style={{ marginTop: '0.25rem' }}>{children}</div>
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  if (!value) return null;
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(7rem, 11rem) minmax(0, 1fr)',
        gap: '0.75rem',
        padding: '0.5rem 0',
        borderTop: '1px solid var(--border)',
      }}
    >
      <dt className="label">{label}</dt>
      <dd style={{ margin: 0 }} className={mono ? 'mono' : undefined}>
        {value}
      </dd>
    </div>
  );
}
