import { useEffect, useState } from 'react'
import { EMBEDDED, inHash } from './project'

export interface Route { view: string; id: string }

/** The hash route: `#/<view>` or `#/<view>/<id>` for an opened row. */
export function route(): Route {
  const [view, id] = location.hash.replace(/^#\/?/, '').replace(/\?.*$/, '').split('/').map(p => {
    try { return decodeURIComponent(p) } catch { return p }
  })
  return { view: view || 'designs', id: id ?? '' }
}

/** The current route, kept up to date on `hashchange`. */
export function useRoute(): Route {
  const [r, setR] = useState<Route>(route)
  useEffect(() => {
    const on = () => setR(route())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return r
}

/** Goes to a view, or to one of its rows, keeping the hub's project. */
export function go(view: string, id = ''): void {
  const key = EMBEDDED ? inHash() : ''
  location.hash = `#/${view}${id ? `/${encodeURIComponent(id)}` : ''}${key ? `?project=${encodeURIComponent(key)}` : ''}`
}
