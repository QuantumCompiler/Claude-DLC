import type { ReactNode } from 'react'
import s from './ActionBar.module.css'

/** A bar of actions that stays at the bottom of the viewport while its section of the page is on screen.
 *  `stacked` lays the children in a column, full width: for a composer. */
export function ActionBar({ status, tone = 'neutral', stacked = false, children }: { status?: ReactNode; tone?: 'neutral' | 'ok' | 'bad'; stacked?: boolean; children?: ReactNode }) {
  if (stacked) return <div className={[s.bar, s.stacked].join(' ')}>{children}</div>
  return (
    <div className={s.bar}>
      <div className={[s.status, s[tone]].join(' ')} role="status" aria-live="polite">{status}</div>
      <div className={s.actions}>{children}</div>
    </div>
  )
}

export type ActionBarProps = Parameters<typeof ActionBar>[0]
