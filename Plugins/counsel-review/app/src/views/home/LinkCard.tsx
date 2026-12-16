import type { ReactNode } from 'react'
import { Card } from '@ink/react'

/** A card that is a plain hash link: the router sends it to the old page when its view is not moved yet. */
export function LinkCard({ href, title, subtitle, aside, children }: {
  href: string
  title?: ReactNode
  subtitle?: ReactNode
  aside?: ReactNode
  children?: ReactNode
}) {
  return (
    <a href={href} style={{ display: 'block', color: 'inherit', textDecoration: 'none' }}>
      <Card interactive title={title} subtitle={subtitle} aside={aside} style={{ height: '100%' }}>{children}</Card>
    </a>
  )
}
