import type { Metadata, Viewport } from 'next';
import { Archivo, IBM_Plex_Mono, Noto_Serif_Ethiopic } from 'next/font/google';

import { Footer, Header } from '@/components/Shell';
import { makeT } from '@/lib/i18n';
import { getLang, getSessionUser, getTheme } from '@/lib/session';

import './globals.css';

/*
  Three type roles, three families.

  Display is Noto Serif Ethiopic for BOTH Amharic and Latin headlines. That is
  the deliberate choice: the Latin forms in an Ethiopic-first family have a
  slightly unfamiliar rhythm, and it makes the product bilingual at the type
  level rather than as a translation layer bolted on afterwards.

  `display: 'swap'` everywhere — Ethiopic subsets are large, and blocking the
  first paint on them would punish exactly the readers the product is for.
*/
const ethiopic = Noto_Serif_Ethiopic({
  subsets: ['ethiopic', 'latin'],
  weight: ['400', '700'],
  variable: '--font-ethiopic',
  display: 'swap',
});

const archivo = Archivo({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-archivo',
  display: 'swap',
});

const plexMono = IBM_Plex_Mono({
  subsets: ['latin'],
  weight: ['400', '500'],
  variable: '--font-mono-plex',
  display: 'swap',
});

export const metadata: Metadata = {
  title: {
    default: 'Jebena Link',
    template: '%s · Jebena Link',
  },
  description:
    'Structured disclosure and introductions between Ethiopian startup founders and investors. Jebena Link does not hold, transfer, or invest investor money.',
  applicationName: 'Jebena Link',
  icons: {
    icon: [
      { url: '/favicon.svg', type: 'image/svg+xml' },
      { url: '/icons/favicon-32.png', sizes: '32x32', type: 'image/png' },
      { url: '/icons/favicon-16.png', sizes: '16x16', type: 'image/png' },
    ],
    apple: [{ url: '/icons/apple-touch-icon.png', sizes: '180x180' }],
    shortcut: ['/favicon.ico'],
  },
  manifest: '/manifest.webmanifest',
  openGraph: {
    title: 'Jebena Link',
    description:
      'Every Ethiopian company here answers the same questions, so investors compare like with like.',
    type: 'website',
  },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#f1f3ed' },
    { media: '(prefers-color-scheme: dark)', color: '#12100e' },
  ],
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [user, lang, theme] = await Promise.all([getSessionUser(), getLang(), getTheme()]);
  const t = makeT(lang);

  return (
    <html
      lang={lang}
      /* 'system' stamps nothing, so prefers-color-scheme decides. An explicit
         choice stamps the attribute and wins over the media query. */
      data-theme={theme === 'system' ? undefined : theme}
      className={`${ethiopic.variable} ${archivo.variable} ${plexMono.variable}`}
      suppressHydrationWarning
    >
      <body>
        <a href="#main" className="skip-link">
          {t('nav.skip')}
        </a>
        <Header user={user} t={t} lang={lang} theme={theme} />
        <main id="main">{children}</main>
        <Footer t={t} />
      </body>
    </html>
  );
}
