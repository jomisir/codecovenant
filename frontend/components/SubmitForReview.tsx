'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

export function SubmitForReview({
  slug,
  label,
  pendingLabel,
  disabled,
}: {
  slug: string;
  label: string;
  pendingLabel: string;
  disabled: boolean;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function submit() {
    setMessage(null);
    setError(null);
    start(async () => {
      const response = await fetch(`/api/proxy/startups/${slug}/submit`, { method: 'POST' });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        setError(data?.error?.detail ?? 'That did not work.');
        return;
      }
      setMessage(data?.detail ?? null);
      router.refresh();
    });
  }

  return (
    <>
      <button
        type="button"
        className="btn btn-primary"
        onClick={submit}
        disabled={pending || disabled}
        title={disabled ? 'Clear the blocking items first.' : undefined}
      >
        {pending ? pendingLabel : label}
      </button>
      {message ? (
        <p className="chip chip-verified" style={{ marginTop: '0.5rem' }}>
          {message}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="small" style={{ color: 'var(--alert)', marginTop: '0.5rem' }}>
          {error}
        </p>
      ) : null}
    </>
  );
}
