'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { makeT, type Lang } from '@/lib/i18n';

export function SignInForm({ lang }: { lang: Lang }) {
  const t = makeT(lang);
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    start(async () => {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        // Django's message is more useful than a generic one — it distinguishes
        // a wrong password from a suspended account and from a console login
        // blocked by the IP allowlist.
        setError(data?.error?.detail ?? t('error.signIn'));
        return;
      }
      router.replace('/discover');
      router.refresh();
    });
  }

  return (
    <form onSubmit={submit} style={{ marginTop: '1.2rem' }}>
      <label style={{ display: 'block' }}>
        <span className="label">{t('auth.email')}</span>
        <input
          className="field"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          required
          style={{ marginTop: '0.3rem' }}
        />
      </label>

      <label style={{ display: 'block', marginTop: '0.9rem' }}>
        <span className="label">{t('auth.password')}</span>
        <input
          className="field"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
          style={{ marginTop: '0.3rem' }}
        />
      </label>

      {error ? (
        <p
          role="alert"
          className="small"
          style={{ color: 'var(--alert)', marginTop: '0.8rem' }}
        >
          {error}
        </p>
      ) : null}

      <button
        type="submit"
        className="btn btn-primary"
        disabled={pending}
        style={{ marginTop: '1.1rem', width: '100%' }}
      >
        {pending ? t('auth.signingIn') : t('auth.signIn')}
      </button>
    </form>
  );
}
