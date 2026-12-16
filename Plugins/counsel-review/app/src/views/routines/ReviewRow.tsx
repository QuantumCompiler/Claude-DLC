import { Badge, LevelBadge, Stack } from '@ink/react'
import { LEVELS, outcomeText, STATUS, took, when } from '../../lib'
import { DIM, RULE } from './shared'
import type { RunListed } from './types'

/** One review in a list: what it was, when and with which routine, and how it came out. */
export function ReviewRow({ r, showRepo }: { r: RunListed; showRepo?: boolean }) {
  const bits = [when(r.started_at)]
  if (showRepo) bits.unshift(r.repo)
  bits.push('routine ' + r.inputs.routine)
  if (took(r)) bits.push(took(r))
  const done = outcomeText(r.outcome)
  return (
    <a href={'#/reviews/' + r.run_id}
      style={{ ...RULE, display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)', color: 'inherit', textDecoration: 'none' }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 'var(--ink-weight-strong)' }}>
          {r.what.title}
          {r.what.subtitle && <span style={{ ...DIM, fontWeight: 'normal' }}>{' ' + r.what.subtitle}</span>}
        </div>
        <div style={DIM}>{bits.join(' · ')}</div>
      </div>
      <Stack row gap={2} align="center" wrap>
        {r.auto && <span title="Run by an automatic review policy"><Badge tone="accent">{'auto · ' + r.auto.policy}</Badge></span>}
        {done && <Badge tone={r.outcome && r.outcome.posted ? 'ok' : 'neutral'}>{done}</Badge>}
        {r.status === 'done' && r.counts
          ? LEVELS.map(([level]) => <LevelBadge key={level} level={level} count={(r.counts && r.counts[level]) || 0} />)
          : <Badge tone={r.status === 'failed' ? 'bad' : 'neutral'}>{STATUS[r.status] || r.status}</Badge>}
      </Stack>
    </a>
  )
}
