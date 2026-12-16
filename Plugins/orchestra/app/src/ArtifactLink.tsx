import type { MouseEvent, ReactNode } from 'react'
import { post } from './api'

const local = (): boolean => location.hostname === '127.0.0.1' || location.hostname === 'localhost'

/** A link to an atlas artifact. On this Mac the hub's server opens it in the default browser, so the hub stays where it is; elsewhere (the phone, another browser) it is the plain link. */
export function ArtifactLink({ url, children }: { url: string; children: ReactNode }) {
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    if (!local() || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    post<{ ok: boolean }>('api/open-artifact', { url }).then(
      r => { if (!r.ok) window.open(url, '_blank', 'noopener,noreferrer') },
      () => { window.open(url, '_blank', 'noopener,noreferrer') },
    )
  }
  return <a href={url} target="_blank" rel="noopener noreferrer" onClick={click}>{children}</a>
}
