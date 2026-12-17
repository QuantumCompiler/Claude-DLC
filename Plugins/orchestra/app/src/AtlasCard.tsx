import type { ReactNode } from 'react'
import { Card, LinkCard } from '@ink/react'
import { openArtifact } from './ArtifactLink'

const dim = { color: 'var(--ink-text-dim)' } as const

/** One project's atlas as a tile. With a published atlas the whole tile is one link (so the tile holds nothing else
 * to click); without one it is a plain tile that says so. */
export function AtlasCard({ title, subtitle, url, children }: { title: ReactNode; subtitle: ReactNode; url: string; children: ReactNode }) {
  if (!url) {
    return (
      <Card title={title} subtitle={subtitle} style={{ height: '100%' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)', overflowWrap: 'anywhere' }}>
          {children}
          <span style={dim}>No atlas published yet.</span>
        </div>
      </Card>
    )
  }
  return (
    <LinkCard href={url} target="_blank" rel="noopener noreferrer" onClick={openArtifact(url)} title={title} subtitle={subtitle}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)', overflowWrap: 'anywhere' }}>
        {children}
        <span style={dim}>Open the atlas</span>
      </div>
    </LinkCard>
  )
}
