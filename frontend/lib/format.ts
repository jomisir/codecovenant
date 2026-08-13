/**
 * Formatting.
 *
 * All figures render in mono with tabular numerals — see `.num` in globals.css.
 * These helpers only decide the characters; the font does the alignment.
 */

import type { Lang } from './i18n';

const LOCALE: Record<Lang, string> = { en: 'en-ET', am: 'am-ET' };

/** Birr, grouped, no decimals unless they carry information. */
export function birr(value: string | number | null | undefined, lang: Lang = 'en'): string {
  if (value === null || value === undefined || value === '') return '—';
  const amount = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(amount)) return '—';
  const hasCents = Math.abs(amount % 1) > 0.004;
  return new Intl.NumberFormat(LOCALE[lang] ?? 'en-ET', {
    minimumFractionDigits: hasCents ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(amount);
}

/** Compact birr for cards: 3.5M, 850K. */
export function birrCompact(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const amount = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(amount)) return '—';
  if (Math.abs(amount) >= 1_000_000) {
    const millions = amount / 1_000_000;
    return `${millions % 1 === 0 ? millions : millions.toFixed(1)}M`;
  }
  if (Math.abs(amount) >= 1_000) {
    const thousands = amount / 1_000;
    return `${thousands % 1 === 0 ? thousands : thousands.toFixed(0)}K`;
  }
  return String(amount);
}

export function integer(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return new Intl.NumberFormat('en-ET').format(value);
}

/**
 * Dates.
 *
 * Timestamps are UTC in the database. The UI is where Ethiopian calendar
 * display would happen; for now this renders the Gregorian date in the user's
 * language, which is what every interview subject actually used in writing.
 */
export function shortDate(
  value: string | null | undefined,
  lang: Lang = 'en',
): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(LOCALE[lang] ?? 'en-ET', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function daysUntil(value: string | null | undefined): number | null {
  if (!value) return null;
  const target = new Date(value).getTime();
  if (Number.isNaN(target)) return null;
  return Math.max(0, Math.ceil((target - Date.now()) / 86_400_000));
}

export function percent(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return `${Math.round(value)}%`;
}

/** Turn a stage or status enum into something readable without a lookup. */
export function humanise(value: string | null | undefined): string {
  if (!value) return '';
  return value.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}
