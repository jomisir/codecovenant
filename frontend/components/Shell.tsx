/**
 * Header and footer.
 *
 * Navigation is capability-driven, not role-driven: the header asks
 * `can(user, Cap)` rather than `user.role === 'admin'`, so it stays in step
 * with the backend's matrix instead of drifting from it.
 */

import Link from 'next/link';

import type { T, Lang } from '@/lib/i18n';
import { canAny, isConsole, type SessionUser, type Theme } from '@/lib/session';

import { Wordmark } from './Logo';
import { LangToggle, ThemeToggle } from './Toggles';
import { SignOutButton } from './SignOutButton';

export function Header({
  user,
  t,
  lang,
  theme,
}: {
  user: SessionUser | null;
  t: T;
  lang: Lang;
  theme: Theme;
}) {
  const links: { href: string; label: string }[] = [
    { href: '/discover', label: t('nav.discover') },
    { href: '/campaigns', label: t('nav.campaigns') },
  ];

  if (canAny(user, 'investor.watchlist', 'intro.view_own')) {
    links.push({ href: '/watchlist', label: t('nav.watchlist') });
  }
  if (canAny(user, 'startup.edit_own')) {
    links.push({ href: '/company', label: t('nav.company') });
  }
  if (isConsole(user)) {
    links.push({ href: '/console', label: t('nav.console') });
  }

  return (
    <header
      style={{
        position: 'sticky',
        top: 0,
        zIndex: 40,
        borderBottom: '1px solid var(--border)',
        background: 'var(--glass-bg-strong)',
        backdropFilter: 'blur(24px) saturate(180%)',
        WebkitBackdropFilter: 'blur(24px) saturate(180%)',
      }}
    >
      <div
        className="shell spread site-header-bar"
        style={{ paddingBlock: '0.7rem', gap: '1rem', flexWrap: 'nowrap' }}
      >
        <Link href="/" style={{ textDecoration: 'none', flex: 'none' }}>
          <Wordmark size={28} />
        </Link>

        <nav
          aria-label="Main"
          className="scroll-x"
          style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', minWidth: 0 }}
        >
          {links.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className="btn btn-quiet btn-sm"
              style={{ whiteSpace: 'nowrap' }}
            >
              {link.label}
            </Link>
          ))}
        </nav>

        <div className="row" style={{ gap: '0.4rem', flexWrap: 'nowrap', flex: 'none' }}>
          <LangToggle lang={lang} label={t('nav.language')} />
          <ThemeToggle theme={theme} label={t('nav.theme')} />
          {user ? (
            <>
              <span
                className="chip"
                title={`${user.full_name} — ${user.display_role}`}
                style={{ maxWidth: '11rem', overflow: 'hidden', textOverflow: 'ellipsis' }}
              >
                {user.display_role}
              </span>
              <SignOutButton label={t('nav.signOut')} />
            </>
          ) : (
            <Link href="/signin" className="btn btn-primary btn-sm">
              {t('nav.signIn')}
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}

export function Footer({ t }: { t: T }) {
  return (
    <footer
      style={{
        marginTop: '4rem',
        borderTop: '1px solid var(--border)',
        background: 'color-mix(in srgb, var(--bg-deep) 55%, transparent)',
      }}
    >
      <div className="shell" style={{ paddingBlock: '2rem' }}>
        {/*
          The trust line. Persistent, in the footer, on every page — and repeated
          on the introduction screen. This constraint is deliberate and has to be
          visible in the interface rather than buried in terms.
        */}
        <p
          style={{
            fontSize: 'var(--step-1)',
            maxWidth: '62ch',
            borderLeft: '2px solid var(--accent)',
            paddingLeft: '0.9rem',
          }}
        >
          {t('footer.boundary')}
        </p>
        <p
          className="muted small"
          style={{ maxWidth: '62ch', marginTop: '0.75rem', paddingLeft: '0.9rem' }}
        >
          {t('footer.crowdfunding')}
        </p>

        <div
          className="row"
          style={{ marginTop: '1.5rem', gap: '1rem', fontSize: 'var(--step-1)' }}
        >
          <Wordmark size={22} />
          <span className="faint small">© {new Date().getFullYear()}</span>
          <Link href="/rules" className="muted small">
            {t('footer.rules')}
          </Link>
          <Link href="/compliance" className="muted small">
            {t('footer.compliance')}
          </Link>
        </div>
      </div>
    </footer>
  );
}
