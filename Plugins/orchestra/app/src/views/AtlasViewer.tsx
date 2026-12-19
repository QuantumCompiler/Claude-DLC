import { Button, EmptyState, PageHeader } from '@ink/react'
import type { HubData } from '../hub'
import { ArtifactLink } from '../ArtifactLink'

/** The atlas Charter built on this computer, shown inside the hub. The page is served by the page server's
 * read-only /atlas/<project key>/ route; the address is relative to the hub page so it also works on the phone. */
export function AtlasViewer({ hub, projectKey }: { hub: HubData; projectKey: string }) {
  const row = hub.projects.find(p => p.key === projectKey)
  const entry = row?.plugins.find(u => u.plugin === 'charter')
  const name = row?.name ?? projectKey
  const back = () => {
    if (history.length > 1) history.back()
    else location.hash = '#/charter'
  }
  const link = entry?.url ? <ArtifactLink url={entry.url}>Open the artifact</ArtifactLink> : null
  return (
    <>
      <PageHeader title={`${name} atlas`} subtitle="Local copy, built on this computer"
        actions={<><Button onClick={back}>Back</Button>{link}</>} />
      {entry?.local ? (
        <iframe title={`${name} atlas`} src={`atlas/${encodeURIComponent(projectKey)}/index.html`}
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
