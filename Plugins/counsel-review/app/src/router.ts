import { useEffect, useState } from 'react'
import { keeping } from './project'

export interface Route { view: string; rest: string[] }

/** The hash route: `#/<view>/<rest…>`. `#/auto` is the old address of `#/automation`; empty is home. */
export function route(): Route {
  const parts = (location.hash.replace(/^#\/?/, '').replace(/\?.*$/, '') || '').split('/').map(p => {
    try { return decodeURIComponent(p) } catch { return p }
  })
  const view = parts[0] || 'home'
  return { view: view === 'auto' ? 'automation' : view, rest: parts.slice(1) }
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
  const hash = keeping(to)
  if (location.hash === hash) window.dispatchEvent(new Event('hashchange'))
  else location.hash = hash
}
