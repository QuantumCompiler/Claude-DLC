/** Where the page keeps the key it was handed: storage only this address's own pages can read. A cookie would be
    sent to every port of this computer. */
const STORE = 'page-key'
const meta = (name: string): string => document.querySelector<HTMLMetaElement>(`meta[name=${name}]`)?.content ?? ''

function key(): string {
  const given = meta('token')
  try {
    if (!given) return localStorage.getItem(STORE) ?? ''
    if (meta('keep') === '1') {
      localStorage.setItem(STORE, given)
      history.replaceState(null, '', '/counsel-review' + location.hash)
    }
  } catch { /* storage refused: the page works until it is reloaded */ }
  return given
}

export const TOKEN = key()

/** The kept key no longer works (it was changed): drop it and load again, which says what to do. */
function forget(): void {
  try {
    if (localStorage.getItem(STORE) !== TOKEN) return
    localStorage.removeItem(STORE)
    if (PHONE) location.replace('signin')
    else location.reload()
  } catch { /* storage refused */ }
}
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
  if (r.status === 403 && body.error === 'forbidden' && TOKEN) forget()
  if (!r.ok) throw new Error(body.error || 'status ' + r.status)
  return body
}

export function apiPost<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'POST', body: JSON.stringify(body) })
}

export interface AppEvent { kind: string; args?: string; [key: string]: unknown }

/** An event for the mod, through the page server. */
export function postEvent(event: AppEvent): Promise<unknown> {
  return apiPost('api/event', event)
}
