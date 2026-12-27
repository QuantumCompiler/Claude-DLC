import type { HTMLAttributes, ReactNode } from 'react'
import s from './Card.module.css'

export type CardProps = Omit<HTMLAttributes<HTMLDivElement>, 'title'> & {
  title?: ReactNode
  subtitle?: ReactNode
  /** Right of the title: a badge, a button. */
  aside?: ReactNode
  /** No padding: for a table or list that runs to the card's edges. */
  flush?: boolean
  /** Hover state, for a card that opens something. */
  interactive?: boolean
}

export function Card({ title, subtitle, aside, flush, interactive, className, children, ...rest }: CardProps) {
  const cls = [s.card, flush && s.flush, interactive && s.interactive, className].filter(Boolean).join(' ')
  return (
    <div className={cls} {...rest}>
      {(title || aside) && (
        <div className={s.header}>
          <div>
            {title && <div className={s.title}>{title}</div>}
            {subtitle && <div className={s.subtitle}>{subtitle}</div>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </div>
  )
}

/** A tinted panel inside a card: code, a quoted finding, a group of rows. */
export function Panel({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={[s.panel, className].filter(Boolean).join(' ')} {...rest} />
}

export function StatCard({ label, value, note }: { label: ReactNode; value: ReactNode; note?: ReactNode }) {
  return (
    <div className={[s.card, s.stat].join(' ')}>
      <span className={s.statLabel}>{label}</span>
      <span className={s.statValue}>{value}</span>
      {note && <span className={s.statNote}>{note}</span>}
    </div>
  )
}
