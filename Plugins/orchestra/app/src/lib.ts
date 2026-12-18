import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { get } from './api'

export function money(v: unknown): string {
  const n = Number(v)
  return '$' + n.toFixed(Math.abs(n) >= 1 ? 2 : 4)
}

export function when(t: unknown): string {
  const d = new Date(t as string)
  return t && !isNaN(d.getTime()) ? d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
}

export function folder(p: unknown): string {
  return p ? String(p).replace(/\/+$/, '').split('/').pop() || '' : ''
}

export function runHref(r: { session: string; run: string }): string {
  return '#/runs/' + encodeURIComponent(r.session) + '/' + encodeURIComponent(r.run)
}

export type Loaded<T> = { data: T | null; error: string | null; reload?: () => void }

/** Reads `path` and again every `every` ms; a newer path ignores an older answer. `null` path reads nothing.
 *  `reload()` reads again now. */
export function usePoll<T = any>(path: string | null, every = 0): Loaded<T> & { reload: () => void } {
  const [state, setState] = useState<Loaded<T> & { path: string | null }>({ data: null, error: null, path })
  const [again, setAgain] = useState(0)
  const reload = useCallback(() => setAgain(n => n + 1), [])
  useEffect(() => {
    if (path === null) return
    let live = true
    const read = () => get<T>(path).then(
      data => { if (live) setState({ data, error: null, path }) },
      (e: Error) => { if (live) setState(s => ({ data: s.path === path ? s.data : null, error: e.message, path })) },
    )
    read()
    const timer = every ? setInterval(read, every) : undefined
    return () => { live = false; if (timer) clearInterval(timer) }
  }, [path, every, again])
  return state.path === path ? { data: state.data, error: state.error, reload } : { data: null, error: null, reload }
}

/** The project picked above the navigation: its key, or '' for all of them. */
export const Project = createContext('')

/** `path`, asking for the picked project only. */
export function useScoped(path: string): string {
  const key = useContext(Project)
  return key ? `${path}${path.includes('?') ? '&' : '?'}project=${encodeURIComponent(key)}` : path
}
