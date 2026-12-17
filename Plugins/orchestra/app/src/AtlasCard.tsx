import type { ReactNode } from 'react'
import { Card } from '@ink/react'
import { openArtifact } from './ArtifactLink'
import './atlas-card.css'

/** One project's atlas as a card. With a published atlas the whole card is one link (so the card holds nothing else
 * to click); without one it is a plain card that says so. */
export function AtlasCard({ title, subtitle, url, children }: { title: ReactNode; subtitle: ReactNode; url: string; children: ReactNode }) {
  if (!url) {
    return (
      <Card title={title} subtitle={subtitle}>
        <div className="atlas-card-body">{children}<span className="atlas-card-note">No atlas published yet.</span></div>
      </Card>
    )
  }
  return (
    <a className="atlas-card" href={url} target="_blank" rel="noopener noreferrer" onClick={openArtifact(url)}>
      <Card interactive title={title} subtitle={subtitle}>
        <div className="atlas-card-body">{children}<span className="atlas-card-go">Open the atlas</span></div>
      </Card>
    </a>
  )
}
