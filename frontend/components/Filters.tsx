'use client';

/**
 * The left rail.
 *
 * Filters live in the URL, not in component state, so a filtered view is
 * shareable and the back button behaves. On mobile the rail collapses to a
 * disclosure rather than a modal — a modal would hide the results you are
 * filtering.
 */

import { useRouter, useSearchParams } from 'next/navigation';
import { useState, useTransition } from 'react';

import { makeT, type Lang } from '@/lib/i18n';
import type { Region, Sector } from '@/lib/types';

type Props = {
  sectors: Sector[];
  regions: Region[];
  lang: Lang;
};

const STAGES = [
  { value: 'idea', label: 'Idea' },
  { value: 'prototype', label: 'Prototype' },
  { value: 'early_revenue', label: 'Early revenue' },
  { value: 'growth', label: 'Growth' },
];

export function Filters({ sectors, regions, lang }: Props) {
  const t = makeT(lang);
  const router = useRouter();
  const params = useSearchParams();
  const [pending, startTransition] = useTransition();
  const [open, setOpen] = useState(false);

  function update(key: string, value: string | null) {
    const next = new URLSearchParams(params.toString());
    if (value === null || value === '' || value === 'any') next.delete(key);
    else next.set(key, value);
    next.delete('page');
    startTransition(() => router.push(`/discover?${next.toString()}`, { scroll: false }));
  }

  function clearAll() {
    startTransition(() => router.push('/discover', { scroll: false }));
  }

  const activeCount = ['sector', 'stage', 'region', 'capital_min', 'capital_max',
    'readiness_min', 'verified_only', 'crowdfunding', 'q'].filter((key) => params.get(key)).length;

  const body = (
    <div className="stack" style={{ '--stack-gap': '1.1rem' } as React.CSSProperties}>
      <Field label={t('discover.filter.search')}>
        <input
          className="field"
          type="search"
          defaultValue={params.get('q') ?? ''}
          onChange={(event) => update('q', event.target.value || null)}
          placeholder="…"
        />
      </Field>

      <Field label={t('discover.filter.sector')}>
        <select
          className="field"
          value={params.get('sector') ?? 'any'}
          onChange={(event) => update('sector', event.target.value)}
        >
          <option value="any">{t('discover.filter.any')}</option>
          {sectors.map((sector) => (
            <option key={sector.slug} value={sector.slug}>
              {lang === 'am' ? sector.name_am : sector.name_en}
            </option>
          ))}
        </select>
      </Field>

      <Field label={t('discover.filter.stage')}>
        <select
          className="field"
          value={params.get('stage') ?? 'any'}
          onChange={(event) => update('stage', event.target.value)}
        >
          <option value="any">{t('discover.filter.any')}</option>
          {STAGES.map((stage) => (
            <option key={stage.value} value={stage.value}>
              {stage.label}
            </option>
          ))}
        </select>
      </Field>

      <Field label={t('discover.filter.region')}>
        <select
          className="field"
          value={params.get('region') ?? 'any'}
          onChange={(event) => update('region', event.target.value)}
        >
          <option value="any">{t('discover.filter.any')}</option>
          {regions.map((region) => (
            <option key={region.slug} value={region.slug}>
              {region.is_sub_city ? '— ' : ''}
              {lang === 'am' ? region.name_am : region.name_en}
            </option>
          ))}
        </select>
      </Field>

      <Field label={t('discover.filter.capital')}>
        <div className="row" style={{ gap: '0.4rem', flexWrap: 'nowrap' }}>
          <input
            className="field num"
            type="number"
            inputMode="numeric"
            placeholder="min"
            defaultValue={params.get('capital_min') ?? ''}
            onChange={(event) => update('capital_min', event.target.value || null)}
          />
          <input
            className="field num"
            type="number"
            inputMode="numeric"
            placeholder="max"
            defaultValue={params.get('capital_max') ?? ''}
            onChange={(event) => update('capital_max', event.target.value || null)}
          />
        </div>
      </Field>

      <Field label={`${t('discover.filter.readiness')}: ${params.get('readiness_min') ?? 0}`}>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          defaultValue={params.get('readiness_min') ?? 0}
          onChange={(event) =>
            update('readiness_min', event.target.value === '0' ? null : event.target.value)
          }
          style={{ width: '100%', accentColor: 'var(--accent)' }}
        />
      </Field>

      <label className="check">
        <input
          type="checkbox"
          checked={params.get('verified_only') === 'true'}
          onChange={(event) => update('verified_only', event.target.checked ? 'true' : null)}
        />
        <span>{t('discover.filter.verified')}</span>
      </label>

      <label className="check">
        <input
          type="checkbox"
          checked={params.get('crowdfunding') === 'true'}
          onChange={(event) => update('crowdfunding', event.target.checked ? 'true' : null)}
        />
        <span>{t('discover.filter.crowdfunding')}</span>
      </label>

      {activeCount > 0 ? (
        <button type="button" className="btn btn-quiet btn-sm" onClick={clearAll}>
          {t('discover.filter.clear')}
        </button>
      ) : null}
    </div>
  );

  // One element, not a fragment. The rail sits in a two-column grid, and a
  // fragment would put the toggle and the rail into two separate grid cells —
  // which pushes the results out of their own column.
  return (
    <div className="filters-col">
      <button
        type="button"
        className="btn btn-quiet filters-toggle"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls="filters-rail"
      >
        {open ? t('discover.filters.hide') : t('discover.filters.show')}
        {activeCount > 0 ? <span className="chip chip-verified">{activeCount}</span> : null}
      </button>

      <aside
        id="filters-rail"
        className={`glass filters-rail ${open ? 'is-open' : ''}`}
        style={{
          padding: '1.2rem',
          opacity: pending ? 0.65 : 1,
          transition: 'opacity 0.16s ease',
        }}
        aria-label={t('discover.filters')}
      >
        <h2 style={{ fontSize: 'var(--step-2)', marginBottom: '1rem' }}>
          {t('discover.filters')}
        </h2>
        {body}
      </aside>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'block' }}>
      <span className="label" style={{ display: 'block', marginBottom: '0.35rem' }}>
        {label}
      </span>
      {children}
    </label>
  );
}
