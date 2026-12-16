import { useEffect, useState } from 'react'
import { keeping } from './project'

export interface Route { view: string; rest: string[] }

/** Addresses from before the pages were gathered into sections, and where each is now. */
const MOVED: [RegExp, string][] = [
  [/^builds(?=$|[/?])/, 'implement'], [/^library(?=$|[/?])/, 'implement/routines'],
  [/^(automation|auto)(?=$|[/?])/, 'reviews/automation'], [/^routines(?=$|[/?])/, 'reviews/routines'],
  [/^projects(?=$|[/?])/, 'settings/projects'],
]

/** A hash (`#/…`) as it is written now. */
export function current(hash: string): string {
  const path = hash.replace(/^#\/?/, '')
  const hit = MOVED.find(([from]) => from.test(path))
  return hit ? '#/' + path.replace(hit[0], hit[1]) : hash
}

/** The hash route: `#/<view>/<rest…>`; empty is home. An old address is replaced by the current one. */
export function route(): Route {
  const now = current(location.hash)
  if (now !== location.hash) history.replaceState(null, '', now)
  const parts = (location.hash.replace(/^#\/?/, '').replace(/\?.*$/, '') || '').split('/').map(p => {
    try { return decodeURIComponent(p) } catch { return p }
  })
  const view = parts[0] || 'home'
  return { view, rest: parts.slice(1) }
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

/** Goes to a hash; when it is already the current one, shows the view again. */
export function go(to: string): void {
  const hash = keeping(current(to))
  if (location.hash === hash) window.dispatchEvent(new Event('hashchange'))
  else location.hash = hash
}
