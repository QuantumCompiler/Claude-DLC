import { useEffect, useRef, useState } from 'react'
import { TOKEN } from '../api'
import type { Plugin } from '../hub'

/** What follows "#/" in a frame's address, without the project the hub appends. */
const routeOf = (hash: string): string => hash.replace(/^#\/?/, '').replace(/\?project=[^&]*$/, '')

/** A plugin's app, framed under the hub's navigation. The hub's address and the frame's follow each other, so a page
 *  of a plugin can be bookmarked. `route` is the frame's part of the address, still encoded. */
export function Frame({ plugin, route, project }: { plugin: Plugin; route: string; project: string }) {
  const frame = useRef<HTMLIFrameElement>(null)
  const inner = (r: string) => `#/${r}${project ? `?project=${encodeURIComponent(project)}` : ''}`
  // the address of the first load only: later changes move the framed page, without loading it again
  const [src] = useState(() => `p/${plugin.id}/?t=${encodeURIComponent(TOKEN)}${inner(route)}`)
  const seen = useRef(route)

  useEffect(() => {
    seen.current = route
    const w = frame.current?.contentWindow
    if (w && w.location.pathname.includes(`/p/${plugin.id}/`) && w.location.hash !== inner(route)) {
      w.location.replace(w.location.pathname + w.location.search + inner(route))
    }
  }, [route, project])

  useEffect(() => {
    const timer = setInterval(() => {
      const w = frame.current?.contentWindow
      if (!w || !w.location.pathname.includes(`/p/${plugin.id}/`)) return
      const now = routeOf(w.location.hash)
      if (now === seen.current) return
      seen.current = now
      history.replaceState(null, '', `#/${plugin.id}${now ? `/${now}` : ''}`)
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }, 400)
    return () => clearInterval(timer)
  }, [plugin.id])

  return <iframe ref={frame} name="ink-embedded" title={plugin.title} src={src} style={{ display: 'block', width: '100%', flex: 1, minHeight: 0, border: 0 }} />
}
