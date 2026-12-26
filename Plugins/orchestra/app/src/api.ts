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
      history.replaceState(null, '', '/' + location.hash)
    }
  } catch { /* storage refused: the page works until it is reloaded */ }
  return given
}

export const TOKEN = key()

/** The kept key no longer works: drop it and load again, which shows the sign-in page. Only a kept key: a page
    served with its token on this computer has none. */
function forget(): void {
  try {
    if (localStorage.getItem(STORE) !== TOKEN) return
    localStorage.removeItem(STORE)
    location.replace('signin')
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
