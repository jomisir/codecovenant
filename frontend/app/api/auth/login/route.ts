/**
 * Sign in.
 *
 * Exchanges email and password for a token pair with Django, then stores both
 * tokens in httpOnly cookies. The tokens never reach client JavaScript, so the
 * browser holds a session it cannot read or exfiltrate.
 */

import { NextRequest, NextResponse } from 'next/server';

import { ACCESS_COOKIE, API_BASE, REFRESH_COOKIE, TENANT_COOKIE } from '@/lib/api';

export const dynamic = 'force-dynamic';

const SECURE = process.env.NODE_ENV === 'production';

export async function POST(request: NextRequest) {
  let payload: { email?: string; password?: string };
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json(
      { error: { code: 'bad_request', detail: 'Send an email and a password.' } },
      { status: 400 },
    );
  }

  const forwarded = request.headers.get('x-forwarded-for')?.split(',')[0]?.trim();

  let upstream: Response;
  try {
    upstream = await fetch(`${API_BASE}/auth/token/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(forwarded ? { 'X-Forwarded-For': forwarded } : {}),
      },
      body: JSON.stringify({ email: payload.email, password: payload.password }),
      cache: 'no-store',
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: 'network',
          detail: 'Could not reach the server. Check your connection and try again.',
        },
      },
      { status: 503 },
    );
  }

  const body = await upstream.json().catch(() => null);

  if (!upstream.ok) {
    // Django returns a specific, useful message for a console account signing
    // in from a network outside the allowlist, and for a suspended account.
    // Pass it through rather than flattening everything to "wrong password".
    return NextResponse.json(body ?? { error: { code: 'error', detail: 'Sign-in failed.' } }, {
      status: upstream.status,
    });
  }

  const response = NextResponse.json({ user: body?.user ?? null });

  response.cookies.set(ACCESS_COOKIE, body.access, {
    httpOnly: true,
    secure: SECURE,
    sameSite: 'lax',
    path: '/',
    maxAge: 60 * 60,
  });
  response.cookies.set(REFRESH_COOKIE, body.refresh, {
    httpOnly: true,
    secure: SECURE,
    sameSite: 'lax',
    path: '/',
    maxAge: 60 * 60 * 24 * 7,
  });

  // Members of exactly one organisation get it selected automatically; anyone
  // in several picks explicitly, so a write can never land on the wrong tenant
  // just because it happened to be first in the list.
  const tenants: { id: string }[] = body?.user?.tenants ?? [];
  if (tenants.length === 1) {
    response.cookies.set(TENANT_COOKIE, tenants[0].id, {
      httpOnly: true,
      secure: SECURE,
      sameSite: 'lax',
      path: '/',
      maxAge: 60 * 60 * 24 * 7,
    });
  }

  return response;
}
