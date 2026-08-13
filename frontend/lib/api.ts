/**
 * Server-side access to the Django API.
 *
 * The browser never talks to Django directly. It calls this Next app, which
 * reads the access token from an httpOnly cookie and forwards the request. Two
 * consequences worth keeping:
 *
 *   - the JWT is not reachable from JavaScript, so an XSS bug cannot steal a
 *     session;
 *   - the Django origin is never in a browser network log, so the API can sit
 *     on a private network with only this app exposed.
 */

import { cookies } from 'next/headers';

export const ACCESS_COOKIE = 'jbn_access';
export const REFRESH_COOKIE = 'jbn_refresh';
export const TENANT_COOKIE = 'jbn_tenant';
export const LANG_COOKIE = 'jbn_lang';
export const THEME_COOKIE = 'jbn_theme';

export const API_BASE =
  process.env.API_BASE_URL?.replace(/\/$/, '') ?? 'http://127.0.0.1:8000/api/v1';

export type ApiError = {
  status: number;
  code: string;
  detail: string;
  fields?: Record<string, string[]>;
};

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: ApiError };

function normaliseError(status: number, body: unknown): ApiError {
  if (body && typeof body === 'object' && 'error' in body) {
    const wrapped = (body as { error: { code?: string; detail?: string; fields?: Record<string, string[]> } })
      .error;
    return {
      status,
      code: wrapped?.code ?? 'error',
      detail: wrapped?.detail ?? 'Something did not work.',
      fields: wrapped?.fields,
    };
  }
  if (body && typeof body === 'object' && 'detail' in body) {
    return { status, code: 'error', detail: String((body as { detail: unknown }).detail) };
  }
  return { status, code: 'error', detail: `Request failed (${status}).` };
}

type RequestOptions = {
  method?: string;
  body?: unknown;
  token?: string | null;
  tenant?: string | null;
  /** Seconds to cache. Anything user-specific must stay 0. */
  revalidate?: number;
  headers?: Record<string, string>;
  forwardIp?: string | null;
};

export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {},
): Promise<ApiResult<T>> {
  const { method = 'GET', body, token, tenant, revalidate = 0, forwardIp } = options;
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;

  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...options.headers,
  };
  if (body !== undefined && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) headers.Authorization = `Bearer ${token}`;
  if (tenant) headers['X-Tenant'] = tenant;
  if (forwardIp) {
    // Django resolves the client IP from X-Forwarded-For counting
    // TRUSTED_PROXY_HOPS from the right, so this BFF appends the real client
    // address as the rightmost hop it is responsible for.
    headers['X-Forwarded-For'] = forwardIp;
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body:
        body === undefined
          ? undefined
          : body instanceof FormData
            ? body
            : JSON.stringify(body),
      next: revalidate > 0 ? { revalidate } : undefined,
      cache: revalidate > 0 ? undefined : 'no-store',
    });
  } catch {
    return {
      ok: false,
      error: {
        status: 503,
        code: 'network',
        detail: 'Could not reach the server. Check your connection and try again.',
      },
    };
  }

  if (response.status === 204) return { ok: true, data: undefined as T };

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) return { ok: false, error: normaliseError(response.status, parsed) };
  return { ok: true, data: parsed as T };
}

/** Read the access token for the current request, if any. */
export async function getToken(): Promise<string | null> {
  const store = await cookies();
  return store.get(ACCESS_COOKIE)?.value ?? null;
}

export async function getTenant(): Promise<string | null> {
  const store = await cookies();
  return store.get(TENANT_COOKIE)?.value ?? null;
}

/** Authenticated fetch using the current request's cookies. */
export async function authedFetch<T>(
  path: string,
  options: Omit<RequestOptions, 'token' | 'tenant'> = {},
): Promise<ApiResult<T>> {
  const [token, tenant] = await Promise.all([getToken(), getTenant()]);
  return apiFetch<T>(path, { ...options, token, tenant });
}

/** Fetch that returns null instead of an error — for optional page sections. */
export async function tryFetch<T>(path: string, options?: Omit<RequestOptions, 'token' | 'tenant'>) {
  const result = await authedFetch<T>(path, options);
  return result.ok ? result.data : null;
}

export type Paginated<T> = {
  count: number;
  page: number;
  pages: number;
  page_size: number;
  next: string | null;
  previous: string | null;
  results: T[];
};
