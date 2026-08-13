'use client';

/**
 * Signal, watchlist, and the introduction composer.
 *
 * The introduction is the only conversion action on a company profile, and it
 * carries the boundary statement plus an explicit consent checkbox. Contact
 * details are never revealed here — the server unlocks them for both sides only
 * once the founder accepts.
 */

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { makeT, type Lang } from '@/lib/i18n';
import type { IntroState } from '@/lib/types';

async function post(path: string, body?: unknown) {
  const response = await fetch(`/api/proxy/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(data?.error?.detail ?? 'Request failed.');
  }
  return data;
}

export function SignalButton({
  slug,
  initial,
  count,
  lang,
}: {
  slug: string;
  initial: boolean;
  count: number;
  lang: Lang;
}) {
  const t = makeT(lang);
  const [on, setOn] = useState(initial);
  const [total, setTotal] = useState(count);
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function toggle() {
    setError(null);
    start(async () => {
      try {
        const data = await post(`signals/${slug}`);
        setOn(Boolean(data.has_signalled));
        setTotal(Number(data.signal_count));
      } catch (exception) {
        setError((exception as Error).message);
      }
    });
  }

  return (
    <div>
      <button
        type="button"
        className={on ? 'btn btn-primary' : 'btn'}
        onClick={toggle}
        disabled={pending}
        aria-pressed={on}
      >
        {on ? t('startup.signalled') : t('startup.castSignal')}
        <span className="num">{total}</span>
      </button>
      {error ? (
        <p className="small" style={{ color: 'var(--alert)', marginTop: '0.35rem' }}>
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function WatchButton({
  slug,
  initial,
  lang,
}: {
  slug: string;
  initial: boolean;
  lang: Lang;
}) {
  const t = makeT(lang);
  const [on, setOn] = useState(initial);
  const [pending, start] = useTransition();

  function toggle() {
    start(async () => {
      try {
        if (on) {
          await fetch(`/api/proxy/investors/watchlist/${slug}`, { method: 'DELETE' });
          setOn(false);
        } else {
          await post('investors/watchlist', { startup: slug });
          setOn(true);
        }
      } catch {
        /* The button state is not worth an error banner; it reverts on reload. */
      }
    });
  }

  return (
    <button
      type="button"
      className={on ? 'btn btn-primary' : 'btn'}
      onClick={toggle}
      disabled={pending}
      aria-pressed={on}
    >
      {on ? t('startup.watching') : t('startup.watch')}
    </button>
  );
}

export function IntroForm({
  slug,
  introState,
  canRequest,
  needsAttestation,
  lang,
}: {
  slug: string;
  introState: IntroState;
  canRequest: boolean;
  needsAttestation: boolean;
  lang: Lang;
}) {
  const t = makeT(lang);
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState('');
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [pending, start] = useTransition();

  const status = introState?.status;

  if (status === 'pending') {
    return <p className="chip">{t('startup.introPending')}</p>;
  }
  if (status === 'accepted') {
    return <p className="chip chip-verified">{t('startup.introAccepted')}</p>;
  }
  if (done) {
    return <p className="chip chip-verified">{t('intro.done')}</p>;
  }
  if (!canRequest) return null;

  if (needsAttestation) {
    return (
      <div className="glass-inset" style={{ padding: '1rem' }}>
        <p className="small">{t('intro.needAttestation')}</p>
        <a href="/investor/attestation" className="btn btn-primary btn-sm" style={{ marginTop: '0.6rem' }}>
          {t('intro.attest')}
        </a>
      </div>
    );
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    start(async () => {
      try {
        await post('intros', { startup: slug, message, consent });
        setDone(true);
        setOpen(false);
        router.refresh();
      } catch (exception) {
        setError((exception as Error).message);
      }
    });
  }

  if (!open) {
    return (
      <button type="button" className="btn btn-primary" onClick={() => setOpen(true)}>
        {t('startup.requestIntro')}
      </button>
    );
  }

  return (
    <form onSubmit={submit} className="glass-inset" style={{ padding: '1.1rem' }}>
      <h3 style={{ fontSize: 'var(--step-3)' }}>{t('intro.title')}</h3>

      <label style={{ display: 'block', marginTop: '0.8rem' }}>
        <span className="label">{t('intro.who')}</span>
        <textarea
          className="field"
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          placeholder={t('intro.placeholder')}
          style={{ marginTop: '0.35rem' }}
          required
        />
      </label>

      {/* Consent is explicit and must be given before contact details can ever
          be exchanged. The server refuses the request without it. */}
      <label className="check" style={{ marginTop: '0.8rem' }}>
        <input
          type="checkbox"
          checked={consent}
          onChange={(event) => setConsent(event.target.checked)}
          required
        />
        <span>{t('intro.consent')}</span>
      </label>

      <p
        className="muted small"
        style={{
          marginTop: '0.8rem',
          borderLeft: '2px solid var(--accent)',
          paddingLeft: '0.75rem',
        }}
      >
        {t('intro.boundary')}
      </p>

      {error ? (
        <p className="small" style={{ color: 'var(--alert)', marginTop: '0.6rem' }}>
          {error}
        </p>
      ) : null}

      <div className="row" style={{ marginTop: '1rem' }}>
        <button type="submit" className="btn btn-primary" disabled={pending || !consent}>
          {pending ? t('intro.submitting') : t('intro.submit')}
        </button>
        <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>
          {t('common.cancel')}
        </button>
      </div>
    </form>
  );
}
