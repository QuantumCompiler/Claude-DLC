const meta = (name: string): string => document.querySelector<HTMLMetaElement>(`meta[name=${name}]`)?.content ?? ''

export const TOKEN = meta('token')
export const BUILD = meta('build')
export const PHONE_MODE = meta('phone')
export const PHONE = PHONE_MODE === '1' || PHONE_MODE === '2'
export const PHONE_RO = PHONE_MODE === '1'
export const PHONE_REFUSED = 'Read only on your phone: do this on your Mac.'

/** A call to the page server: the token on every call, a JSON `{error}` as the message. */
export async function api<T>(path: string, opts: RequestInit = {}): Promise<T> {
  if (PHONE_RO && opts.method && opts.method !== 'GET') throw new Error(PHONE_REFUSED)
  const r = await fetch(path, { ...opts, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' } })
  const body = (await r.json()) as T & { error?: string }
  if (!r.ok) throw new Error(body.error || 'status ' + r.status)
  return body
}

export function apiPost<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'POST', body: JSON.stringify(body) })
}

export interface AppEvent { kind: string; args?: string; [key: string]: unknown }

/** An event for the mod, through the page server. */
export function postEvent(event: AppEvent): Promise<unknown> {
  return apiPost('/api/event', event)
}
