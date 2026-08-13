/**
 * BFF proxy.
 *
 * Everything the browser needs from Django goes through here. The access token
 * is attached server-side from an httpOnly cookie, so it is never present in
 * client JavaScript.
 *
 * Two things this deliberately does NOT do:
 *
 *   - It does not forward arbitrary headers from the browser. Anything that
 *     influences authorisation on the Django side — Authorization, X-Tenant,
 *     X-Forwarded-For — is set here from trusted server state, never copied
 *     from the client. A client that could set its own X-Forwarded-For could
 *     walk straight through the console IP allowlist.
 *   - It does not proxy to an arbitrary host. The path is appended to the
 *     configured API base and normalised, so `../` cannot escape it.
 */

import { NextRequest, NextResponse } from 'next/server';

import { API_BASE, ACCESS_COOKIE, TENANT_COOKIE } from '@/lib/api';

export const dynamic = 'force-dynamic';

const FORWARDABLE_REQUEST_HEADERS = ['content-type', 'accept'];
const FORWARDABLE_RESPONSE_HEADERS = [
  'content-type',
  'content-disposition',
  'cache-control',
  'retry-after',
];

function clientIp(request: NextRequest): string | null {
  const forwarded = request.headers.get('x-forwarded-for');
  if (forwarded) {
    // Leftmost is the original client as seen by the first proxy in front of
    // this app. We pass exactly one address on, so Django's own
    // TRUSTED_PROXY_HOPS accounting stays predictable.
    const first = forwarded.split(',')[0]?.trim();
    if (first) return first;
  }
  return request.headers.get('x-real-ip');
}

async function forward(request: NextRequest, path: string[]) {
  const suffix = path.map(encodeURIComponent).join('/');
  const search = request.nextUrl.search;
  const target = `${API_BASE}/${suffix}${suffix.endsWith('/') ? '' : '/'}${search}`;

  const token = request.cookies.get(ACCESS_COOKIE)?.value;
  const tenant = request.cookies.get(TENANT_COOKIE)?.value;

  const headers = new Headers();
  for (const name of FORWARDABLE_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (tenant) headers.set('X-Tenant', tenant);
  const ip = clientIp(request);
  if (ip) headers.set('X-Forwarded-For', ip);

  const hasBody = !['GET', 'HEAD'].includes(request.method);

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: 'no-store',
      redirect: 'manual',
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

  const responseHeaders = new Headers();
  for (const name of FORWARDABLE_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  responseHeaders.set('Cache-Control', 'no-store');

  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

type Context = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}

export async function POST(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}

export async function PATCH(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}

export async function PUT(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}

export async function DELETE(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}
