/**
 * The standardised disclosure table.
 *
 * Every field is always shown. A field with no answer renders as an explicit
 * gap in --alert reading "Not provided" — never omitted, never blank, never
 * quietly collapsed. Absence is information, and it is the single strongest
 * thing this screen says to an investor.
 *
 * Note the boolean handling: `false` is a real answer and renders as "No". Only
 * `answered === false` is a gap. Treating a falsy value as missing would show
 * "we hold no licences" as an information gap, which is both wrong and unfair
 * to a founder who answered honestly.
 */

import type { Lang, T } from '@/lib/i18n';
import type { DisclosureRow } from '@/lib/types';

const GROUP_LABELS: Record<string, { en: string; am: string }> = {
  identity: { en: 'Identity and legality', am: 'ማንነትና ሕጋዊነት' },
  financial: { en: 'Financial clarity', am: 'የፋይናንስ ግልጽነት' },
  traction: { en: 'Traction evidence', am: 'የእድገት ማስረጃ' },
  team: { en: 'Team', am: 'ቡድን' },
  ask: { en: 'The ask', am: 'ጥያቄው' },
  risk: { en: 'Risk', am: 'ስጋት' },
};

export function DisclosureTable({
  rows,
  t,
  lang,
}: {
  rows: DisclosureRow[];
  t: T;
  lang: Lang;
}) {
  const groups = new Map<string, DisclosureRow[]>();
  for (const row of rows) {
    const list = groups.get(row.group) ?? [];
    list.push(row);
    groups.set(row.group, list);
  }

  const answered = rows.filter((row) => row.answered).length;

  return (
    <section className="glass" style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)' }}>
      <div className="spread">
        <h2 style={{ fontSize: 'var(--step-4)' }}>{t('startup.disclosure')}</h2>
        <span className="chip num">
          {answered}/{rows.length}
        </span>
      </div>
      <p className="muted small" style={{ marginTop: '0.4rem', maxWidth: '62ch' }}>
        {t('startup.disclosureNote')}
      </p>

      {[...groups.entries()].map(([group, groupRows]) => (
        <div key={group} style={{ marginTop: '1.5rem' }}>
          <h3 className="label" style={{ marginBottom: '0.5rem' }}>
            {GROUP_LABELS[group]?.[lang] ?? GROUP_LABELS[group]?.en ?? group}
          </h3>
          <dl style={{ margin: 0 }}>
            {groupRows.map((row) => (
              <div
                key={row.key}
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(9rem, 15rem) minmax(0, 1fr)',
                  gap: '0.75rem',
                  padding: '0.6rem 0',
                  borderTop: '1px solid var(--border)',
                  alignItems: 'baseline',
                }}
                className="disclosure-row"
              >
                <dt style={{ fontSize: 'var(--step-1)', color: 'var(--fg-muted)' }}>
                  {lang === 'am' && row.label_am ? row.label_am : row.label_en}
                  {row.is_required ? (
                    <span className="faint" aria-hidden="true">
                      {' '}
                      *
                    </span>
                  ) : null}
                </dt>
                <dd style={{ margin: 0 }}>
                  <DisclosureValue row={row} t={t} lang={lang} />
                </dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
    </section>
  );
}

function DisclosureValue({ row, t, lang }: { row: DisclosureRow; t: T; lang: Lang }) {
  if (!row.answered) {
    return <span className="gap-chip">{t('startup.notProvided')}</span>;
  }

  if (row.field_type === 'boolean') {
    return (
      <span className="mono">{row.value === true ? t('common.yes') : t('common.no')}</span>
    );
  }

  if (row.field_type === 'enum') {
    const option = row.enum_options?.find((item) => item.value === String(row.value));
    const label = option
      ? lang === 'am' && option.label_am
        ? option.label_am
        : option.label_en
      : String(row.value);
    return <span>{label}</span>;
  }

  if (row.field_type === 'number' || row.field_type === 'money') {
    const numeric = Number(row.value);
    return (
      <span className="num">
        {Number.isFinite(numeric) ? numeric.toLocaleString('en-ET') : String(row.value)}
      </span>
    );
  }

  if (row.field_type === 'long_text') {
    return (
      <p style={{ fontSize: 'var(--step-1)', whiteSpace: 'pre-wrap' }}>{String(row.value)}</p>
    );
  }

  return <span>{String(row.value)}</span>;
}
