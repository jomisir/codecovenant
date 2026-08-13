import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { authedFetch } from '@/lib/api';
import { birr, integer, shortDate } from '@/lib/format';
import { makeT } from '@/lib/i18n';
import { can, getLang, getSessionUser, isConsole } from '@/lib/session';

export const metadata: Metadata = { title: 'Console' };
export const dynamic = 'force-dynamic';

type Overview = {
  queue: { open: number; claimed: number };
  startups: { total: number; published: number; in_review: number };
  campaigns: { live: number; in_review: number; target_met: number };
  introductions: { pending: number; accepted: number };
  users: Record<string, number>;
  money?: {
    contributions_settled: number;
    contributions_pending: number;
    disbursements_awaiting_approval: number;
  };
};

type QueueItem = {
  id: string;
  item_type: string;
  state: string;
  startup_name: string;
  startup_slug: string;
  readiness_score: number;
  document_type: string;
  campaign_slug: string;
  created_at: string;
};

type IPRule = {
  id: string;
  label: string;
  cidr: string;
  roles: string[];
  is_active: boolean;
  is_live: boolean;
};

type Disbursement = {
  id: string;
  campaign_slug: string;
  amount_birr: string;
  status: string;
  requested_by_email: string;
  requested_at: string;
  payout_account_name: string;
  payout_account_last4: string;
};

type Session = {
  client_ip: string | null;
  ip_country: string;
  console_ip_allowed: boolean | null;
};

export default async function ConsolePage() {
  const [lang, user] = await Promise.all([getLang(), getSessionUser()]);
  if (!user) redirect('/signin');
  if (!isConsole(user)) redirect('/');
  const t = makeT(lang);

  const [overviewResult, queueResult, sessionResult, allowlistResult, payoutsResult] =
    await Promise.all([
      authedFetch<Overview>('/console/overview/'),
      authedFetch<{ results: QueueItem[] }>('/console/queue/?state=open&page_size=10'),
      authedFetch<Session>('/auth/session/'),
      can(user, 'security.ip_allowlist_view')
        ? authedFetch<{ results: IPRule[] }>('/console/security/ip-allowlist/')
        : Promise.resolve(null),
      can(user, 'disbursement.approve')
        ? authedFetch<{ results: Disbursement[] }>(
            '/campaigns/console/disbursements/?status=requested',
          )
        : Promise.resolve(null),
    ]);

  const overview = overviewResult.ok ? overviewResult.data : null;
  const queue = queueResult.ok ? queueResult.data.results : [];
  const session = sessionResult.ok ? sessionResult.data : null;
  const allowlist = allowlistResult?.ok ? allowlistResult.data.results : [];
  const payouts = payoutsResult?.ok ? payoutsResult.data.results : [];

  return (
    <div className="shell" style={{ paddingBlock: '2rem' }}>
      <div className="spread">
        <h1 style={{ fontSize: 'var(--step-4)' }}>{t('console.title')}</h1>
        <span className="chip chip-verified">{user.display_role}</span>
      </div>

      {/* Where this session is coming from. A console user who gets locked out
          later should be able to see the address that was allowed. */}
      {session ? (
        <p className="faint small mono" style={{ marginTop: '0.4rem' }}>
          {session.client_ip ?? 'unknown'}
          {session.ip_country ? ` · ${session.ip_country}` : ''}
          {session.console_ip_allowed === false ? ' · outside the allowlist' : ''}
        </p>
      ) : null}

      {overview ? (
        <section
          style={{
            marginTop: '1.25rem',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 11rem), 1fr))',
            gap: '0.8rem',
          }}
        >
          <Stat label="Queue open" value={overview.queue.open} />
          <Stat label="Published" value={overview.startups.published} />
          <Stat label="In review" value={overview.startups.in_review} />
          <Stat label="Live campaigns" value={overview.campaigns.live} />
          <Stat label="Intros pending" value={overview.introductions.pending} />
          {overview.money ? (
            <Stat
              label="Payouts to approve"
              value={overview.money.disbursements_awaiting_approval}
              alert={overview.money.disbursements_awaiting_approval > 0}
            />
          ) : null}
        </section>
      ) : null}

      <section className="glass" style={{ padding: '1.4rem', marginTop: '1.25rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>{t('console.queue')}</h2>
        {queue.length === 0 ? (
          <p className="muted small" style={{ marginTop: '0.6rem' }}>{t('console.emptyQueue')}</p>
        ) : (
          <div className="scroll-x" style={{ marginTop: '0.8rem' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: '38rem' }}>
              <thead>
                <tr>
                  <Th>Type</Th>
                  <Th>Company</Th>
                  <Th>Readiness</Th>
                  <Th>Submitted</Th>
                </tr>
              </thead>
              <tbody>
                {queue.map((item) => (
                  <tr key={item.id} style={{ borderTop: '1px solid var(--border)' }}>
                    <Td>
                      <span className="chip">{item.item_type.replace(/_/g, ' ')}</span>
                    </Td>
                    <Td>{item.startup_name || item.campaign_slug || '—'}</Td>
                    <Td className="num">{item.readiness_score || '—'}</Td>
                    <Td className="mono small">{shortDate(item.created_at, lang)}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/*
        Payout approval. Moderators never see this section — they hold no money
        capability at all, by construction, so `can(user, ...)` is false and the
        request is never made.
      */}
      {can(user, 'disbursement.approve') ? (
        <section className="glass" style={{ padding: '1.4rem', marginTop: '1rem' }}>
          <h2 style={{ fontSize: 'var(--step-3)' }}>{t('console.disbursements')}</h2>
          <p className="muted small" style={{ marginTop: '0.4rem' }}>{t('console.twoPerson')}</p>
          {payouts.length === 0 ? (
            <p className="muted small" style={{ marginTop: '0.6rem' }}>{t('console.emptyQueue')}</p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.8rem' }}>
              {payouts.map((payout) => (
                <li
                  key={payout.id}
                  className="spread"
                  style={{ padding: '0.7rem 0', borderTop: '1px solid var(--border)' }}
                >
                  <div>
                    <strong className="num">
                      {birr(payout.amount_birr, lang)} {t('common.birr')}
                    </strong>
                    <p className="faint small mono">
                      {payout.campaign_slug} · {payout.payout_account_name} · ••••
                      {payout.payout_account_last4}
                    </p>
                    <p className="faint small">requested by {payout.requested_by_email}</p>
                  </div>
                  <span className="chip">{payout.status}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {can(user, 'security.ip_allowlist_view') ? (
        <section className="glass" style={{ padding: '1.4rem', marginTop: '1rem' }}>
          <h2 style={{ fontSize: 'var(--step-3)' }}>{t('console.ipAllowlist')}</h2>
          <p className="muted small" style={{ marginTop: '0.4rem' }}>{t('console.ipNote')}</p>
          <ul style={{ listStyle: 'none', padding: 0, marginTop: '0.8rem' }}>
            {allowlist.map((rule) => (
              <li
                key={rule.id}
                className="spread"
                style={{ padding: '0.55rem 0', borderTop: '1px solid var(--border)' }}
              >
                <span>
                  <span className="mono">{rule.cidr}</span>
                  <span className="muted small"> — {rule.label}</span>
                </span>
                <span className={rule.is_live ? 'chip chip-verified' : 'chip'}>
                  {rule.is_live ? 'active' : 'inactive'}
                  {rule.roles.length ? ` · ${rule.roles.join(', ')}` : ''}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {overview ? (
        <section className="glass" style={{ padding: '1.4rem', marginTop: '1rem' }}>
          <h2 style={{ fontSize: 'var(--step-3)' }}>Accounts by role</h2>
          <div className="row" style={{ marginTop: '0.7rem', gap: '0.5rem' }}>
            {Object.entries(overview.users).map(([role, count]) => (
              <span key={role} className="chip">
                {role} <span className="num">{integer(count)}</span>
              </span>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

function Stat({ label, value, alert }: { label: string; value: number; alert?: boolean }) {
  return (
    <div className="glass" style={{ padding: '1rem' }}>
      <div className="label">{label}</div>
      <div
        className="num"
        style={{
          fontSize: 'var(--step-4)',
          color: alert ? 'var(--alert)' : 'var(--fg)',
        }}
      >
        {integer(value)}
      </div>
    </div>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return (
    <th className="label" style={{ textAlign: 'left', paddingBottom: '0.5rem' }}>
      {children}
    </th>
  );
}

function Td({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <td className={className} style={{ padding: '0.6rem 0.5rem 0.6rem 0' }}>
      {children}
    </td>
  );
}
