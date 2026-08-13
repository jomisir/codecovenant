import type { Metadata } from 'next';
import Link from 'next/link';
import { Suspense } from 'react';

import { SignUpForm } from '@/components/SignUpForm';
import { makeT } from '@/lib/i18n';
import { getLang } from '@/lib/session';

export const metadata: Metadata = { title: 'Create an account' };

export default async function SignUpPage() {
  const lang = await getLang();
  const t = makeT(lang);

  return (
    <div className="shell" style={{ paddingBlock: '3rem', maxWidth: '38rem' }}>
      <div className="glass" style={{ padding: '1.75rem' }}>
        <h1 style={{ fontSize: 'var(--step-4)' }}>{t('auth.createAccount')}</h1>
        <Suspense fallback={null}>
          <SignUpForm lang={lang} />
        </Suspense>
        <p className="muted small" style={{ marginTop: '1rem' }}>
          {t('auth.haveAccount')} <Link href="/signin">{t('auth.signIn')}</Link>
        </p>
      </div>
    </div>
  );
}
