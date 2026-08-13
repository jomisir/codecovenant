/** Session, theme and language read from cookies on the server. */

import { cookies } from 'next/headers';

import { authedFetch, LANG_COOKIE, THEME_COOKIE } from './api';
import type { Lang } from './i18n';

export type Tenant = {
  id: string;
  name: string;
  slug: string;
  tenant_role: string;
  tenant_type: string;
  status: string;
};

export type SessionUser = {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  role: 'superadmin' | 'admin' | 'moderator' | 'investor' | 'startup';
  display_role: string;
  preferred_language: Lang;
  capabilities: string[];
  tenants: Tenant[];
};

export type Theme = 'light' | 'dark' | 'system';

export async function getSessionUser(): Promise<SessionUser | null> {
  const result = await authedFetch<SessionUser>('/auth/me/');
  return result.ok ? result.data : null;
}

export async function getLang(): Promise<Lang> {
  const store = await cookies();
  const value = store.get(LANG_COOKIE)?.value;
  return value === 'am' ? 'am' : 'en';
}

export async function getTheme(): Promise<Theme> {
  const store = await cookies();
  const value = store.get(THEME_COOKIE)?.value;
  if (value === 'light' || value === 'dark') return value;
  return 'system';
}

/** Does this user hold every capability named? */
export function can(user: SessionUser | null, ...capabilities: string[]): boolean {
  if (!user) return false;
  return capabilities.every((capability) => user.capabilities.includes(capability));
}

/** Does this user hold any of these capabilities? */
export function canAny(user: SessionUser | null, ...capabilities: string[]): boolean {
  if (!user) return false;
  return capabilities.some((capability) => user.capabilities.includes(capability));
}

export const CONSOLE_ROLES = ['superadmin', 'admin', 'moderator'];

export function isConsole(user: SessionUser | null): boolean {
  return !!user && CONSOLE_ROLES.includes(user.role);
}
