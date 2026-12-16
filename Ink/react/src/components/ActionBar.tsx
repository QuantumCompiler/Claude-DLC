import type { ReactNode } from 'react'
import s from './ActionBar.module.css'

/** A bar of actions that stays at the bottom of the viewport while its section of the page is on screen. */
export function ActionBar({ status, tone = 'neutral', children }: { status?: ReactNode; tone?: 'neutral' | 'ok' | 'bad'; children?: ReactNode }) {
  return (
    <div className={s.bar}>
      <div className={[s.status, s[tone]].join(' ')} role="status" aria-live="polite">{status}</div>
      <div className={s.actions}>{children}</div>
    </div>
  )
}

export type ActionBarProps = Parameters<typeof ActionBar>[0]
