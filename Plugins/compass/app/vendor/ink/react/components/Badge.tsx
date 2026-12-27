import type { ReactNode } from 'react'
import s from './Badge.module.css'

export type Tone = 'neutral' | 'accent' | 'ok' | 'warn' | 'bad' | 'info'
export type Level = 'critical' | 'medium' | 'low'

export function Badge({ tone = 'neutral', dot, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  return <span className={[s.badge, s[tone]].join(' ')}>{dot && <span className={s.dot} />}{children}</span>
}

const LEVEL_NAMES: Record<Level, string> = { critical: 'Critical', medium: 'Medium', low: 'Low' }

/** A review finding's level, in the same colors in every plugin. */
export function LevelBadge({ level, count }: { level: Level; count?: number }) {
  return <span className={[s.badge, s[level]].join(' ')}>{LEVEL_NAMES[level]}{count !== undefined && ` ${count}`}</span>
}
