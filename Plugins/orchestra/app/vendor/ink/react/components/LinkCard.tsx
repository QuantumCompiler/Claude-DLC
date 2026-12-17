import type { AnchorHTMLAttributes, ReactNode } from 'react'
import { Card } from './Card'
import s from './LinkCard.module.css'

export type LinkCardProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'title'> & {
  title?: ReactNode
  subtitle?: ReactNode
  /** Right of the title: a badge. */
  aside?: ReactNode
}

/**
 * A card that is one link. The whole card is the anchor, so a card inside a LinkCard must hold nothing else
 * interactive: no button, no link, no field (an interactive element inside an `<a>` is invalid and breaks the click).
 */
export function LinkCard({ title, subtitle, aside, className, children, ...rest }: LinkCardProps) {
  return (
    <a className={[s.link, className].filter(Boolean).join(' ')} {...rest}>
      <Card interactive title={title} subtitle={subtitle} aside={aside} style={{ height: '100%' }}>
        {children}
      </Card>
    </a>
  )
}
