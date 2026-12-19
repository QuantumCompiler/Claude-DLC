import type { ReactNode } from 'react'
import { Card, LinkCard, Mono } from '@ink/react'
import { ArtifactLink, openArtifact } from './ArtifactLink'

const dim = { color: 'var(--ink-text-dim)' } as const
const body = { display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)', overflowWrap: 'anywhere' } as const

/** One project's atlas as a tile. With a local copy the whole tile is one link to it inside the hub (so the tile holds
 * nothing else to click) and the artifact's link sits under it; with only a published atlas the tile opens that;
 * without either it is a plain tile that says so. */
export function AtlasCard({ title, subtitle, url, project, local, children }: {
  title: ReactNode; subtitle: ReactNode; url: string; project: string; local: boolean; children: ReactNode
}) {
  if (local) {
    const card = (
      <LinkCard href={`#/charter/atlas/${encodeURIComponent(project)}`} title={title} subtitle={subtitle}>
        <div style={body}>
          {children}
          <span style={dim}>Open the atlas</span>
        </div>
      </LinkCard>
    )
    if (!url) return card
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-1)' }}>
        {card}
        <span style={dim}><ArtifactLink url={url}>Open the artifact</ArtifactLink></span>
      </div>
    )
  }
  if (!url) {
    return (
      <Card title={title} subtitle={subtitle} style={{ height: '100%' }}>
        <div style={body}>
          {children}
          <span style={dim}>No atlas published yet.</span>
        </div>
      </Card>
    )
  }
  return (
    <LinkCard href={url} target="_blank" rel="noopener noreferrer" onClick={openArtifact(url)} title={title} subtitle={subtitle}>
      <div style={body}>
        {children}
        <span style={dim}>Open the artifact</span>
        <span style={dim}>No local copy built yet. Run <Mono>/charter:run</Mono> in the project.</span>
      </div>
    </LinkCard>
  )
}
