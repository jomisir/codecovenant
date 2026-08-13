'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

export function IntroRespond({
  introId,
  acceptLabel,
  declineLabel,
}: {
  introId: string;
  acceptLabel: string;
  declineLabel: string;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function respond(accept: boolean) {
    setError(null);
    start(async () => {
      const response = await fetch(`/api/proxy/intros/${introId}/respond`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accept }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        setError(data?.error?.detail ?? 'That did not work.');
        return;
      }
      router.refresh();
    });
  }

  return (
    <div style={{ marginTop: '0.8rem' }}>
      <div className="row" style={{ gap: '0.5rem' }}>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => respond(true)}
          disabled={pending}
        >
          {acceptLabel}
        </button>
        <button
          type="button"
          className="btn btn-quiet btn-sm"
          onClick={() => respond(false)}
          disabled={pending}
        >
          {declineLabel}
        </button>
      </div>
      {error ? (
        <p role="alert" className="small" style={{ color: 'var(--alert)', marginTop: '0.4rem' }}>
          {error}
        </p>
      ) : null}
    </div>
  );
}
