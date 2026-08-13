'use client';

/**
 * Theme and language switches.
 *
 * Both write a cookie and refresh, so the next server render already has the
 * right value. The theme is also applied to <html> immediately, so the change
 * is instant rather than waiting on a round trip.
 */

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import type { Lang } from '@/lib/i18n';
import type { Theme } from '@/lib/session';

async function savePrefs(body: { theme?: Theme; lang?: Lang }) {
  await fetch('/api/prefs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function ThemeToggle({ theme, label }: { theme: Theme; label: string }) {
  const router = useRouter();
  const [current, setCurrent] = useState<Theme>(theme);
  const [, startTransition] = useTransition();

  function cycle() {
    // system → dark → light → system. Keeping "system" in the cycle matters:
    // it is the only setting that follows the reader's device at dusk.
    const next: Theme = current === 'system' ? 'dark' : current === 'dark' ? 'light' : 'system';
    setCurrent(next);

    const root = document.documentElement;
    if (next === 'system') root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', next);

    void savePrefs({ theme: next });
    startTransition(() => router.refresh());
  }

  return (
    <button
      type="button"
      className="btn btn-quiet btn-sm"
      onClick={cycle}
      aria-label={`${label} (${current})`}
      title={`${label}: ${current}`}
    >
      {current === 'dark' ? <MoonIcon /> : current === 'light' ? <SunIcon /> : <AutoIcon />}
    </button>
  );
}

export function LangToggle({ lang, label }: { lang: Lang; label: string }) {
  const router = useRouter();
  const [current, setCurrent] = useState<Lang>(lang);
  const [, startTransition] = useTransition();

  function toggle() {
    const next: Lang = current === 'en' ? 'am' : 'en';
    setCurrent(next);
    document.documentElement.lang = next;
    void savePrefs({ lang: next });
    startTransition(() => router.refresh());
  }

  return (
    <button
      type="button"
      className="btn btn-quiet btn-sm"
      onClick={toggle}
      aria-label={label}
      title={label}
      style={{ fontFamily: current === 'am' ? 'var(--font-display)' : 'var(--font-body)' }}
    >
      {current === 'en' ? 'አማ' : 'EN'}
    </button>
  );
}

function SunIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="4.5" stroke="currentColor" strokeWidth="1.8" />
      <path
        d="M12 2v2.5M12 19.5V22M22 12h-2.5M4.5 12H2M19 5l-1.8 1.8M6.8 17.2 5 19M19 19l-1.8-1.8M6.8 6.8 5 5"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function AutoIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="1.8" />
      <path d="M12 3.5v17a8.5 8.5 0 0 0 0-17Z" fill="currentColor" />
    </svg>
  );
}
