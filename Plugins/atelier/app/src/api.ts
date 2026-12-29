import { useEffect, useState } from 'react'

/** Where the page keeps the key it was handed: storage only this address's own pages can read. A cookie would be
    sent to every port of this computer. */
const STORE = 'atelier-key'
const meta = (name: string): string => document.querySelector<HTMLMetaElement>(`meta[name=${name}]`)?.content ?? ''

/** The key the page was given, else the kept one. A given key always wins, and is kept only when `keep` says so: a
    framed page and a preview's page store nothing. */
function key(): string {
  const given = meta('token')
  try {
    if (!given) return localStorage.getItem(STORE) ?? ''
    if (meta('keep') === '1') {
      localStorage.setItem(STORE, given)
      history.replaceState(null, '', '/atelier' + location.hash) // the page lives at the short address
    }
  } catch { /* storage refused: the page works until it is reloaded */ }
  return given
}

export const TOKEN = key()

/** The kept key no longer works: drop it and load again, which says how to get a new one. Only a kept key: a
    preview's page or a framed one has none. */
function forget(): void {
  try {
    if (localStorage.getItem(STORE) !== TOKEN) return
    localStorage.removeItem(STORE)
    location.reload()
  } catch { /* storage refused */ }
}

/** A call to the page server: the token on every call, a JSON `{error}` as the message. */
export async function api<T>(path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, { headers: { 'X-Token': TOKEN }, signal })
  let body: T & { error?: string }
  try {
    body = (await r.json()) as T & { error?: string }
  } catch {
    throw new Error('status ' + r.status)
  }
  if (r.status === 403 && body.error === 'forbidden' && TOKEN) forget()
  // a row's own `error` comes with status 200 and is the row's, not the call's
  if (!r.ok) throw new Error(body.error || 'status ' + r.status)
  return body
}

export interface Load<T> { data?: T; error?: string; retry: () => void }

/** What `path` answers; neither `data` nor `error` while it is read. `null` reads nothing. */
export function useLoad<T>(path: string | null): Load<T> {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null })
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    if (path === null) return
    const ctl = new AbortController()
    setState({ path })
    api<T>(path, ctl.signal).then(
      data => { if (!ctl.signal.aborted) setState({ path, data }) },
      (e: unknown) => { if (!ctl.signal.aborted) setState({ path, error: e instanceof Error ? e.message : String(e) }) },
    )
    return () => ctl.abort()
  }, [path, turn])
  const mine = state.path === path
  return {
    data: mine ? state.data : undefined,
    error: mine ? state.error : undefined,
    retry: () => setTurn(n => n + 1),
  }
}

/** An API path for the project `key`; with no key the server says that no project is picked. */
export function apiPath(name: 'listing' | 'item', key: string, more: Record<string, string> = {}): string {
  const q = new URLSearchParams(key ? { project: key, ...more } : more).toString()
  return q ? `api/${name}?${q}` : `api/${name}`
}
