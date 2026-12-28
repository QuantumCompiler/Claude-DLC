import { useEffect, useRef, useState } from 'react'
import { Button, EmptyState, PageHeader } from '@ink/react'
import type { HubData } from '../hub'
import { ArtifactLink } from '../ArtifactLink'

// The atlas is a project's own files: it runs without the app's origin (the server's response says the same).
const SANDBOX = 'allow-scripts allow-popups allow-popups-to-escape-sandbox allow-downloads'

// The only fragment put on the frame's address: a ticket's anchor. It comes from the hub's own address, which anyone
// can type, so anything else opens the atlas at its start.
const ANCHOR = /^issue-[a-z0-9-]+$/

/** The atlas Charter built on this computer, shown inside the hub. The page is served by the page server's
 * read-only /atlas/<project key>/ route; the address is relative to the hub page so it also works on the phone.
 * With a ticket's `anchor` it opens at that ticket. */
export function AtlasViewer({ hub, projectKey, anchor }: { hub: HubData; projectKey: string; anchor?: string }) {
  const at = anchor && ANCHOR.test(anchor) ? `#${anchor}` : ''
  const row = hub.projects.find(p => p.key === projectKey)
  const entry = row?.plugins.find(u => u.plugin === 'charter')
  const name = row?.name ?? projectKey
  const back = () => {
    if (history.length > 1) history.back()
    else location.hash = '#/charter'
  }
  const frame = useRef<HTMLIFrameElement>(null)
  // The atlas's own "← Library" link (it points at claude.ai, where the person would have to sign in) asks the hub,
  // through the script the page server adds to the atlas, to go back to Charter's library view.
  useEffect(() => {
    const on = (e: MessageEvent) => {
      // The frame is sandboxed, so its origin reads "null": the window it came from is what is checked.
      if (e.origin === 'null' && e.source === frame.current?.contentWindow
        && e.data?.orchestraAtlas === 'library') location.hash = '#/charter'
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [])
  // The local copy is the project's committed build: it is behind the published atlas until the project is pulled or
  // /charter:run builds it again. Say so, with both figures, instead of showing old numbers as current.
  const published = (label: string) => entry?.summary.find(x => x.label === label)?.value
  const [built, setBuilt] = useState<{ closed?: number; total?: number } | null>(null)
  useEffect(() => {
    setBuilt(null)
    if (!entry?.local) return
    fetch(`atlas/${encodeURIComponent(projectKey)}/tickets/built-files.json`, { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).then(d => setBuilt(d?.summary ?? null)).catch(() => setBuilt(null))
  }, [projectKey, entry?.local])
  const nowClosed = Number(published('tickets closed')), nowTotal = Number(published('tickets total'))
  const old = built && typeof built.closed === 'number' && Number.isFinite(nowClosed)
    && (built.closed !== nowClosed || built.total !== nowTotal)
  const subtitle = old
    ? `Local copy: ${built.closed} of ${built.total} tickets closed; the published atlas has ${nowClosed} of ${nowTotal}. Pull the project, or run /charter:run, to update it.`
    : 'Local copy, built on this computer'
  const link = entry?.url ? <ArtifactLink url={entry.url}>Open the artifact</ArtifactLink> : null
  return (
    <>
      <PageHeader title={`${name} atlas`} subtitle={subtitle}
        actions={<><Button onClick={back}>Back</Button>{link}</>} />
      {entry?.local ? (
        <iframe ref={frame} title={`${name} atlas`} sandbox={SANDBOX} src={`atlas/${encodeURIComponent(projectKey)}/index.html${at}`}
          style={{
            display: 'block', width: '100%', height: 'calc(100dvh - 12rem)', minHeight: '24rem',
            border: '1px solid var(--ink-border)', borderRadius: 'var(--ink-radius-l)',
          }} />
      ) : (
        <EmptyState title="No local copy of this atlas yet." action={link ?? undefined} />
      )}
    </>
  )
}
