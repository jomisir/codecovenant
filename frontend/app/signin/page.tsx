import type { Metadata } from 'next';
import Link from 'next/link';

import { SignInForm } from '@/components/SignInForm';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'Sign in' };

const DEMO_ACCOUNTS = [
  { email: 'thewodros.investor@nisir.example.et', role: 'Investor (accredited)' },
  { email: 'hiwot@diasporafund.example', role: 'Investor (diaspora)' },
  { email: 'thewodros@nisir.example.et', role: 'Startup' },
  { email: 'moderator@jebena.link', role: 'Moderator' },
  { email: 'admin@jebena.link', role: 'Admin' },
  { email: 'superadmin@jebena.link', role: 'Superadmin' },
];

export default async function SignInPage() {
  const lang = await getLang();
  const t = makeT(lang);

  return (
    <div
      className="shell"
      style={{ paddingBlock: '3rem', maxWidth: '60rem' }}
    >
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 20rem), 1fr))',
          gap: '1.5rem',
          alignItems: 'start',
        }}
      >
        <div className="glass" style={{ padding: '1.75rem' }}>
          <h1 style={{ fontSize: 'var(--step-4)' }}>{t('auth.signIn')}</h1>
          <SignInForm lang={lang} />
          <p className="muted small" style={{ marginTop: '1rem' }}>
            {t('auth.noAccount')}{' '}
            <Link href="/signup">{t('auth.createAccount')}</Link>
          </p>
        </div>

        {/*
          Demo credentials on the sign-in page.

          This exists because the seed builds a specific world and the pitch has
          to move between roles quickly. It is gated on NODE_ENV so a production
          build never advertises accounts.
        */}
        {process.env.NODE_ENV !== 'production' ? (
          <div className="glass-inset" style={{ padding: '1.4rem' }}>
            <h2 className="label">{t('auth.demoTitle')}</h2>
            <p className="muted small" style={{ marginTop: '0.4rem' }}>
              Password for all seeded accounts:{' '}
              <code className="mono">JebenaDemo2026!</code>
            </p>
            <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.8rem' }}>
              {DEMO_ACCOUNTS.map((account) => (
                <li
                  key={account.email}
                  style={{ padding: '0.4rem 0', borderTop: '1px solid var(--border)' }}
                >
                  <div className="mono small">{account.email}</div>
                  <div className="faint small">{account.role}</div>
                </li>
              ))}
            </ul>
            <p className="faint small" style={{ marginTop: '0.8rem' }}>
              Console roles are additionally restricted by the IP allowlist. The seed
              allows loopback and private ranges.
            </p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
