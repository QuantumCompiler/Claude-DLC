/** Where the page keeps the key it was handed: storage only this address's own pages can read. A cookie would be
    sent to every port of this computer. */
const STORE = 'orchestra-key' // not 'page-key': a framed plugin page on this origin uses that name
const OLD_STORE = 'page-key' // where the key was kept before; read once, to stay signed in
const meta = (name: string): string => document.querySelector<HTMLMetaElement>(`meta[name=${name}]`)?.content ?? ''

/** The kept key, moved from the old name when it is still there. */
function kept(): string {
  const now = localStorage.getItem(STORE)
  if (now !== null) return now
  const old = localStorage.getItem(OLD_STORE)
  if (old === null) return ''
  try {
    localStorage.setItem(STORE, old)
    localStorage.removeItem(OLD_STORE)
  } catch { /* storage refused: it stays under the old name */ }
  return old
}

function key(): string {
  const given = meta('token')
  try {
    if (!given) return kept()
    if (meta('keep') === '1') {
      localStorage.setItem(STORE, given)
      // the phone signs in at /signin and stays at /; on this computer the page lives at the short address
      history.replaceState(null, '', (location.pathname === '/signin' ? '/' : '/orchestra') + location.hash)
    }
  } catch { /* storage refused: the page works until it is reloaded */ }
  return given
}

export const TOKEN = key()

/** Whether the page is open on the computer the server runs on, not on a phone. */
export const LOCAL = location.hostname === '127.0.0.1' || location.hostname === 'localhost'

/** The kept key no longer works: drop it and load again, which says how to get a new one (the phone's sign-in
    page, or here how to open the app). Only a kept key: a preview's page or a framed one has none. */
function forget(): void {
  try {
    const at = [STORE, OLD_STORE].find(name => localStorage.getItem(name) === TOKEN)
    if (!at) return
    localStorage.removeItem(at)
    if (LOCAL) location.reload()
    else location.replace('signin')
  } catch { /* storage refused */ }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(path, { ...init, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' } })
  const body = await r.json()
  if (r.status === 403 && body.error === 'forbidden' && TOKEN) forget()
  if (!r.ok) throw new Error(body.error || `status ${r.status}`)
  return body as T
}

export function get<T = any>(path: string): Promise<T> {
  return request<T>(path)
}

export function post<T = any>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: 'POST', body: JSON.stringify(body) })
}
