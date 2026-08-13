'use client';

/**
 * Contribute to a community campaign.
 *
 * The acknowledgement checkbox is not decoration. The server refuses the
 * request without it and the database refuses the row without it — a
 * contribution that has not been acknowledged as "not an investment" is not
 * representable. Ticking it here is the first of those three gates, and the one
 * the contributor actually reads.
 *
 * On submit the server starts a Chapa checkout and returns a URL; the browser
 * is redirected there to pay. Settlement is confirmed by webhook, and by a
 * verify-on-return check when the contributor comes back.
 */

import { useState, useTransition } from 'react';

import { birr } from '@/lib/format';
import { bilingual, makeT, type Lang } from '@/lib/i18n';
import type { CampaignDetail } from '@/lib/types';

export function ContributeForm({
  campaign,
  lang,
}: {
  campaign: CampaignDetail;
  lang: Lang;
}) {
  const t = makeT(lang);
  const [amount, setAmount] = useState('500');
  const [reward, setReward] = useState<string>('');
  const [message, setMessage] = useState('');
  const [anonymous, setAnonymous] = useState(false);
  const [ack, setAck] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    start(async () => {
      const response = await fetch(`/api/proxy/campaigns/${campaign.slug}/contribute`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          amount_birr: amount,
          reward: reward || null,
          message,
          display_anonymously: anonymous,
          terms_ack: ack,
        }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        setError(data?.error?.detail ?? t('error.generic'));
        return;
      }
      if (data?.checkout_url) {
        window.location.href = data.checkout_url;
        return;
      }
      setError(t('error.generic'));
    });
  }

  return (
    <form onSubmit={submit}>
      <label style={{ display: 'block' }}>
        <span className="label">{t('campaigns.amount')}</span>
        <input
          className="field num"
          type="number"
          inputMode="decimal"
          min={10}
          step="10"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          required
          style={{ marginTop: '0.3rem', fontSize: 'var(--step-3)' }}
        />
      </label>

      {campaign.rewards.length > 0 ? (
        <label style={{ display: 'block', marginTop: '0.8rem' }}>
          <span className="label">{t('campaigns.rewards')}</span>
          <select
            className="field"
            value={reward}
            onChange={(event) => {
              setReward(event.target.value);
              const chosen = campaign.rewards.find((item) => item.id === event.target.value);
              if (chosen && Number(amount) < Number(chosen.minimum_birr)) {
                setAmount(String(Math.ceil(Number(chosen.minimum_birr))));
              }
            }}
            style={{ marginTop: '0.3rem' }}
          >
            <option value="">—</option>
            {campaign.rewards
              .filter((item) => item.is_available)
              .map((item) => (
                <option key={item.id} value={item.id}>
                  {bilingual(lang, item, 'title')} · {birr(item.minimum_birr, lang)}+
                </option>
              ))}
          </select>
        </label>
      ) : null}

      <label style={{ display: 'block', marginTop: '0.8rem' }}>
        <span className="label">{t('campaigns.message')}</span>
        <textarea
          className="field"
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          maxLength={280}
          style={{ marginTop: '0.3rem', minHeight: '4.5rem' }}
        />
      </label>

      <label className="check" style={{ marginTop: '0.7rem' }}>
        <input
          type="checkbox"
          checked={anonymous}
          onChange={(event) => setAnonymous(event.target.checked)}
        />
        <span>{t('campaigns.anonymous')}</span>
      </label>

      <label className="check" style={{ marginTop: '0.7rem' }}>
        <input
          type="checkbox"
          checked={ack}
          onChange={(event) => setAck(event.target.checked)}
          required
        />
        <span>{t('campaigns.ack')}</span>
      </label>

      {error ? (
        <p role="alert" className="small" style={{ color: 'var(--alert)', marginTop: '0.7rem' }}>
          {error}
        </p>
      ) : null}

      <button
        type="submit"
        className="btn btn-primary"
        disabled={pending || !ack}
        style={{ width: '100%', marginTop: '1rem' }}
      >
        {pending ? t('campaigns.contributing') : t('campaigns.contribute')}
      </button>

      <p className="faint small" style={{ marginTop: '0.5rem', textAlign: 'center' }}>
        {t('campaigns.payBy')}
      </p>
    </form>
  );
}
