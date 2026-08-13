import type { Metadata } from 'next';

import { apiFetch } from '@/lib/api';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'The rulebook' };

type RuleSpec = {
  id: string;
  group: string;
  points: number;
  severity: 'info' | 'warn' | 'block';
  pass_en: string;
  fail_en: string;
  remedy_en: string;
  unlocks_en: string;
};

type RuleSet = {
  name: string;
  title: string;
  description: string;
  rules: RuleSpec[];
};

/**
 * The whole rulebook, published.
 *
 * A founder should be able to read exactly what the platform will check before
 * they start filling anything in, and an investor should be able to see what a
 * readiness score is actually made of. Publishing the rules is the opposite of
 * the information asymmetry this product exists to attack, so this page is
 * public and unauthenticated.
 */
export default async function RulesPage() {
  const lang = await getLang();
  const t = makeT(lang);
  const result = await apiFetch<{ rulesets: RuleSet[] }>('/rules/', { revalidate: 300 });
  const rulesets = result.ok ? result.data.rulesets : [];

  return (
    <div className="shell" style={{ paddingBlock: '2.5rem', maxWidth: '58rem' }}>
      <h1 style={{ fontSize: 'var(--step-4)' }}>{t('footer.rules')}</h1>
      <p className="muted" style={{ marginTop: '0.6rem', maxWidth: '62ch' }}>
        Every check Jebena Link makes, in the order it makes them. Nothing is hidden:
        the same rules run on your profile, on the review queue, and on the command
        line.
      </p>

      {rulesets.map((ruleset) => {
        const scored = ruleset.rules.reduce((total, rule) => total + rule.points, 0);
        const blocking = ruleset.rules.filter((rule) => rule.severity === 'block').length;
        return (
          <section
            key={ruleset.name}
            className="glass"
            style={{ padding: 'clamp(1.1rem, 3vw, 1.6rem)', marginTop: '1.25rem' }}
          >
            <div className="spread">
              <h2 style={{ fontSize: 'var(--step-3)' }}>{ruleset.title}</h2>
              <span className="chip num">
                {scored > 0 ? `${scored} points` : `${blocking} blocking`}
              </span>
            </div>
            <p className="muted small" style={{ marginTop: '0.5rem', maxWidth: '64ch' }}>
              {ruleset.description}
            </p>

            <ul style={{ listStyle: 'none', padding: 0, marginTop: '1rem' }}>
              {ruleset.rules.map((rule) => (
                <li
                  key={rule.id}
                  style={{ padding: '0.75rem 0', borderTop: '1px solid var(--border)' }}
                >
                  <div className="row" style={{ gap: '0.5rem' }}>
                    <span
                      className={
                        rule.severity === 'block'
                          ? 'chip chip-alert'
                          : rule.severity === 'warn'
                            ? 'chip'
                            : 'chip chip-verified'
                      }
                    >
                      {rule.severity}
                    </span>
                    <code className="mono small">{rule.id}</code>
                    {rule.points > 0 ? (
                      <span className="chip num">{rule.points}</span>
                    ) : null}
                  </div>
                  <p style={{ marginTop: '0.35rem' }}>{rule.fail_en || rule.pass_en}</p>
                  {rule.remedy_en ? (
                    <p className="muted small" style={{ marginTop: '0.2rem', maxWidth: '64ch' }}>
                      → {rule.remedy_en}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        );
      })}

      {rulesets.length === 0 ? (
        <div className="glass" style={{ padding: '2rem', marginTop: '1.25rem' }}>
          <p className="muted">{t('error.network')}</p>
        </div>
      ) : null}
    </div>
  );
}
