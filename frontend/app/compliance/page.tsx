import type { Metadata } from 'next';

import { apiFetch } from '@/lib/api';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'Compliance' };

type Meta = {
  policy_version: string;
  tracks: {
    introductions: { holds_funds: boolean; statement: string };
    crowdfunding: {
      enabled: boolean;
      model: string;
      holds_funds: boolean;
      statement: string;
      contribution_min_birr: string;
      contribution_max_birr: string;
      platform_fee_percent: string;
    };
  };
  thresholds: { readiness_publish: number; readiness_campaign: number };
  signal_disclaimer: string;
};

export default async function CompliancePage() {
  const lang = await getLang();
  const t = makeT(lang);
  const result = await apiFetch<Meta>('/meta/', { revalidate: 300 });
  const meta = result.ok ? result.data : null;

  return (
    <div className="shell" style={{ paddingBlock: '2.5rem', maxWidth: '52rem' }}>
      <h1 style={{ fontSize: 'var(--step-4)' }}>{t('footer.compliance')}</h1>
      <p className="muted" style={{ marginTop: '0.6rem', maxWidth: '62ch' }}>
        Jebena Link runs two tracks that are kept apart in the data model, in the
        permission matrix, and in the money flow. What follows is what each one does
        and does not do.
      </p>

      <section className="glass" style={{ padding: '1.5rem', marginTop: '1.25rem' }}>
        <span className="chip chip-verified">Track A · no money</span>
        <h2 style={{ fontSize: 'var(--step-3)', marginTop: '0.7rem' }}>
          Investor introductions
        </h2>
        <p style={{ marginTop: '0.6rem', maxWidth: '62ch' }}>
          {meta?.tracks.introductions.statement ?? t('footer.boundary')}
        </p>
        <ul className="muted small" style={{ marginTop: '0.8rem', paddingLeft: '1.1rem' }}>
          <li>No funds are collected, held, pooled or transmitted.</li>
          <li>No securities are offered, issued or transferred.</li>
          <li>No equity is allocated by the platform, ever, on any signal.</li>
          <li>
            Investor accounts self-attest to professional status; there is no public
            retail solicitation.
          </li>
        </ul>
      </section>

      <section className="glass" style={{ padding: '1.5rem', marginTop: '1rem' }}>
        <span className="chip chip-alert">Track B · money is held</span>
        <h2 style={{ fontSize: 'var(--step-3)', marginTop: '0.7rem' }}>
          Community crowdfunding
        </h2>
        <p style={{ marginTop: '0.6rem', maxWidth: '62ch' }}>
          {meta?.tracks.crowdfunding.statement ?? t('footer.crowdfunding')}
        </p>
        <ul className="muted small" style={{ marginTop: '0.8rem', paddingLeft: '1.1rem' }}>
          <li>
            Reward and donation based only. A contribution buys no shares, no dividend,
            no profit share and no repayment right — enforced by a database constraint,
            not by a setting.
          </li>
          <li>
            Contributions are earmarked to the campaign the contributor chose and can
            only be disbursed to that campaign&apos;s company, or refunded.
          </li>
          <li>
            Every movement of money is an append-only ledger row. Update and delete are
            blocked by a database trigger.
          </li>
          <li>
            A payout needs two different people: one to request, one to approve.
            Moderators hold no money capability at all.
          </li>
        </ul>
      </section>

      <section className="glass" style={{ padding: '1.5rem', marginTop: '1rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>Known gaps, stated openly</h2>
        <ul className="muted small" style={{ marginTop: '0.8rem', paddingLeft: '1.1rem' }}>
          <li>
            <strong>Data localisation.</strong> Proclamation No. 1321/2024 requires
            personal data collected in Ethiopia to be stored on servers in Ethiopia.
            This build runs on foreign-hosted infrastructure. Production moves to
            Ethiopian-hosted Postgres and object storage.
          </li>
          <li>
            <strong>Licensing.</strong> Holding third-party funds in Track B sits inside
            the NBE payment-services perimeter and, depending on how it is read, the
            ECMA crowdfunding-intermediary category under Proclamation No. 1248/2021.
            The stated path is the ECMA regulatory sandbox before any licence
            application.
          </li>
          <li>
            <strong>KYC/AML.</strong> Designed for, not implemented at production grade.
            Fayda eKYC is on the roadmap.
          </li>
        </ul>
      </section>

      <section className="glass" style={{ padding: '1.5rem', marginTop: '1rem' }}>
        <h2 style={{ fontSize: 'var(--step-3)' }}>Community signal</h2>
        <p style={{ marginTop: '0.6rem', maxWidth: '62ch' }}>
          {meta?.signal_disclaimer ?? t('startup.signalMeaning')}
        </p>
      </section>

      {meta ? (
        <p className="faint small mono" style={{ marginTop: '1.5rem' }}>
          policy {meta.policy_version} · publish ≥ {meta.thresholds.readiness_publish} ·
          campaign ≥ {meta.thresholds.readiness_campaign} · fee{' '}
          {meta.tracks.crowdfunding.platform_fee_percent}%
        </p>
      ) : null}
    </div>
  );
}
