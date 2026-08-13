'use client';

/**
 * Sort.
 *
 * The default is readiness. That is a product statement, not a technical one:
 * completeness ranks, popularity does not. Community signal is available as an
 * explicit choice and never as the default, so a company cannot rise up the
 * list by being liked rather than by being legible.
 */

import { useRouter, useSearchParams } from 'next/navigation';
import { useTransition } from 'react';

import { makeT, type Lang } from '@/lib/i18n';

export function SortControl({ lang }: { lang: Lang }) {
  const t = makeT(lang);
  const router = useRouter();
  const params = useSearchParams();
  const [pending, startTransition] = useTransition();
  const current = params.get('sort') ?? 'readiness';

  const options = [
    { value: 'readiness', label: t('discover.sort.readiness') },
    { value: 'completeness', label: t('discover.sort.completeness') },
    { value: 'signal', label: t('discover.sort.signal') },
    { value: 'recent', label: t('discover.sort.recent') },
    { value: 'capital', label: t('discover.sort.capital') },
  ];

  function change(value: string) {
    const next = new URLSearchParams(params.toString());
    if (value === 'readiness') next.delete('sort');
    else next.set('sort', value);
    next.delete('page');
    startTransition(() => router.push(`/discover?${next.toString()}`, { scroll: false }));
  }

  return (
    <label className="row" style={{ gap: '0.5rem', opacity: pending ? 0.6 : 1 }}>
      <span className="label">{t('discover.sort')}</span>
      <select
        className="field"
        style={{ width: 'auto' }}
        value={current}
        onChange={(event) => change(event.target.value)}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}
