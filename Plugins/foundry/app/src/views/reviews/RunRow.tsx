import type { ReactNode } from 'react'
import { Badge, LevelBadge, Stack } from '@ink/react'
import { LEVELS, outcomeText, STATUS } from '../../lib'
import { DIM, RULE } from '../routines/shared'
import type { ListedRun } from './types'

/** A row of the Reviews list or of a runs page: a checkbox, the link (title, subtitle, date · routine · time) and how it came out. */
export function RunRow({ r, href, title, subtitle, bits, lead, chips }: {
  r: ListedRun
  href: string
  title: ReactNode
  subtitle?: string
  bits: string[]
  /** The checkbox. */
  lead: ReactNode
  /** Badges before the automatic, outcome and level ones: the runs count, "latest". */
  chips?: ReactNode
}) {
  const done = outcomeText(r.outcome)
  return (
    <div style={{ ...RULE, display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)' }}>
      {lead}
      <a href={href} style={{ flex: 1, minWidth: 0, color: 'inherit', textDecoration: 'none' }}>
        <div style={{ fontWeight: 'var(--ink-weight-strong)' }}>
          {title}
          {subtitle && <span style={{ ...DIM, fontWeight: 'normal' }}>{' ' + subtitle}</span>}
        </div>
        <div style={DIM}>{bits.join(' · ')}</div>
      </a>
      <Stack row gap={2} align="center" wrap>
        {chips}
        {r.auto && <span title="Run by an automatic review policy"><Badge tone="accent">{'auto · ' + r.auto.policy}</Badge></span>}
        {done && <Badge tone={r.outcome && r.outcome.posted ? 'ok' : 'neutral'}>{done}</Badge>}
        {!!r.not_read && <Badge tone="warn">{r.not_read + (r.not_read === 1 ? ' file' : ' files') + ' not read'}</Badge>}
        {r.status === 'done' && r.counts
          ? LEVELS.map(([level, name]) => {
            const n = r.counts?.[level] || 0
            return <span key={level} title={n + ' ' + name}><LevelBadge level={level} count={n} /></span>
          })
          : <Badge tone={r.status === 'failed' ? 'bad' : 'neutral'}>{STATUS[r.status] || r.status}</Badge>}
      </Stack>
    </div>
  )
}
