/**
 * Theme and language.
 *
 * Stored server-side in cookies rather than localStorage so the very first
 * server render already knows them — that is what stops the page flashing the
 * wrong theme or the wrong language before hydration.
 */

import { NextRequest, NextResponse } from 'next/server';

import { LANG_COOKIE, THEME_COOKIE } from '@/lib/api';

export const dynamic = 'force-dynamic';

const YEAR = 60 * 60 * 24 * 365;

export async function POST(request: NextRequest) {
  const payload = await request.json().catch(() => ({}));
  const response = NextResponse.json({ ok: true });

  if (payload.theme === 'light' || payload.theme === 'dark' || payload.theme === 'system') {
    response.cookies.set(THEME_COOKIE, payload.theme, {
      path: '/',
      maxAge: YEAR,
      sameSite: 'lax',
    });
  }
  if (payload.lang === 'en' || payload.lang === 'am') {
    response.cookies.set(LANG_COOKIE, payload.lang, {
      path: '/',
      maxAge: YEAR,
      sameSite: 'lax',
    });
  }
  return response;
}
