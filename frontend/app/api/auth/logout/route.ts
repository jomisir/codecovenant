import { NextResponse } from 'next/server';

import { ACCESS_COOKIE, REFRESH_COOKIE, TENANT_COOKIE } from '@/lib/api';

export const dynamic = 'force-dynamic';

export async function POST() {
  const response = NextResponse.json({ ok: true });
  for (const name of [ACCESS_COOKIE, REFRESH_COOKIE, TENANT_COOKIE]) {
    response.cookies.set(name, '', { path: '/', maxAge: 0 });
  }
  return response;
}
