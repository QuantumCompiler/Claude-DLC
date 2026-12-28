import { useEffect, useState } from 'react'

export const TOKEN = document.querySelector<HTMLMetaElement>('meta[name=token]')?.content ?? ''

/** A call to the page server: the token on every call, a JSON `{error}` as the message. */
export async function api<T>(path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, { headers: { 'X-Token': TOKEN }, signal })
  let body: T & { error?: string }
  try {
    body = (await r.json()) as T & { error?: string }
  } catch {
    throw new Error('status ' + r.status)
  }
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
