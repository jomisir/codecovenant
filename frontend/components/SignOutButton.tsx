'use client';

import { useRouter } from 'next/navigation';
import { useTransition } from 'react';

export function SignOutButton({ label }: { label: string }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  async function signOut() {
    await fetch('/api/auth/logout', { method: 'POST' });
    startTransition(() => {
      router.replace('/');
      router.refresh();
    });
  }

  return (
    <button type="button" className="btn btn-quiet btn-sm" onClick={signOut} disabled={pending}>
      {label}
    </button>
  );
}
