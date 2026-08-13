'use client';

/**
 * Registration.
 *
 * Consent is captured per purpose at the moment of collection, which is what
 * Proclamation No. 1321/2024 requires — terms and privacy are separate ticks
 * and neither is pre-checked, and communications is genuinely optional.
 *
 * Only investor and startup accounts can be created here. Moderator and
 * administrator accounts are provisioned by a superadmin; the API refuses a
 * console role from this endpoint regardless of what the form sends.
 */

import { useRouter, useSearchParams } from 'next/navigation';
import { useState, useTransition } from 'react';

import { makeT, type Lang } from '@/lib/i18n';

export function SignUpForm({ lang }: { lang: Lang }) {
  const t = makeT(lang);
  const router = useRouter();
  const params = useSearchParams();
  const [role, setRole] = useState<'investor' | 'startup'>(
    params.get('role') === 'startup' ? 'startup' : 'investor',
  );
  const [form, setForm] = useState({
    email: '',
    password: '',
    full_name: '',
    phone: '',
    organisation_name: '',
  });
  const [terms, setTerms] = useState(false);
  const [privacy, setPrivacy] = useState(false);
  const [comms, setComms] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string[]>>({});
  const [pending, start] = useTransition();

  function set(key: keyof typeof form, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setFieldErrors({});
    start(async () => {
      const response = await fetch('/api/proxy/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...form,
          role,
          preferred_language: document.documentElement.lang === 'am' ? 'am' : 'en',
          accept_terms: terms,
          accept_privacy: privacy,
          accept_communications: comms,
        }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        setError(data?.error?.detail ?? t('error.generic'));
        setFieldErrors(data?.error?.fields ?? {});
        return;
      }

      // Sign in immediately so the new account lands somewhere useful rather
      // than on a "now go and sign in" screen.
      const login = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: form.email, password: form.password }),
      });
      router.replace(login.ok ? (role === 'startup' ? '/company' : '/discover') : '/signin');
      router.refresh();
    });
  }

  return (
    <form onSubmit={submit} style={{ marginTop: '1.2rem' }}>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="label">{t('auth.role')}</legend>
        <div className="row" style={{ gap: '0.5rem', marginTop: '0.4rem' }}>
          <button
            type="button"
            className={role === 'investor' ? 'btn btn-primary btn-sm' : 'btn btn-quiet btn-sm'}
            onClick={() => setRole('investor')}
            aria-pressed={role === 'investor'}
          >
            {t('auth.roleInvestor')}
          </button>
          <button
            type="button"
            className={role === 'startup' ? 'btn btn-primary btn-sm' : 'btn btn-quiet btn-sm'}
            onClick={() => setRole('startup')}
            aria-pressed={role === 'startup'}
          >
            {t('auth.roleStartup')}
          </button>
        </div>
      </fieldset>

      <Field label={t('auth.fullName')} error={fieldErrors.full_name}>
        <input
          className="field"
          value={form.full_name}
          onChange={(event) => set('full_name', event.target.value)}
          required
          autoComplete="name"
        />
      </Field>

      {role === 'startup' ? (
        <Field label={t('auth.organisation')} error={fieldErrors.organisation_name}>
          <input
            className="field"
            value={form.organisation_name}
            onChange={(event) => set('organisation_name', event.target.value)}
            required
            autoComplete="organization"
          />
        </Field>
      ) : null}

      <Field label={t('auth.email')} error={fieldErrors.email}>
        <input
          className="field"
          type="email"
          value={form.email}
          onChange={(event) => set('email', event.target.value)}
          required
          autoComplete="email"
        />
      </Field>

      <Field label={t('auth.phone')} error={fieldErrors.phone}>
        <input
          className="field mono"
          value={form.phone}
          onChange={(event) => set('phone', event.target.value)}
          autoComplete="tel"
          placeholder="+251…"
        />
      </Field>

      <Field label={t('auth.password')} error={fieldErrors.password}>
        <input
          className="field"
          type="password"
          value={form.password}
          onChange={(event) => set('password', event.target.value)}
          required
          minLength={10}
          autoComplete="new-password"
        />
      </Field>

      <div className="stack" style={{ '--stack-gap': '0.6rem', marginTop: '1rem' } as React.CSSProperties}>
        <label className="check">
          <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} required />
          <span>{t('auth.terms')}</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={privacy} onChange={(e) => setPrivacy(e.target.checked)} required />
          <span>{t('auth.privacy')}</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={comms} onChange={(e) => setComms(e.target.checked)} />
          <span>{t('auth.comms')}</span>
        </label>
      </div>

      {error ? (
        <p role="alert" className="small" style={{ color: 'var(--alert)', marginTop: '0.8rem' }}>
          {error}
        </p>
      ) : null}

      <button
        type="submit"
        className="btn btn-primary"
        disabled={pending || !terms || !privacy}
        style={{ width: '100%', marginTop: '1.1rem' }}
      >
        {pending ? t('auth.creating') : t('auth.createAccount')}
      </button>
    </form>
  );
}

function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string[];
  children: React.ReactNode;
}) {
  return (
    <label style={{ display: 'block', marginTop: '0.9rem' }}>
      <span className="label">{label}</span>
      <div style={{ marginTop: '0.3rem' }}>{children}</div>
      {error?.length ? (
        <span className="small" style={{ color: 'var(--alert)' }}>
          {error.join(' ')}
        </span>
      ) : null}
    </label>
  );
}
