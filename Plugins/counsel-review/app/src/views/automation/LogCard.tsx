import { Badge, Button, Card, EmptyState, Mono, Stack } from '@ink/react'
import { when } from '../../lib'
import { go } from '../../router'
import { A_AGAIN, A_DECISIONS, A_EVENTS } from './meta'
import type { AutoState } from './types'

/** What happened: every automatic review, and every request a policy skipped, newest first. */
export function LogCard({ d }: { d: AutoState }) {
  const shown = d.log.filter(e => e.event !== 'started' || (d.running && d.running.key === e.key)).slice(0, 50)
  return (
    <Card title="What happened">
      <Stack gap={3}>
        {!shown.length && <EmptyState title="Nothing yet. Every automatic review, and every request a policy skipped, is listed here." />}
        {shown.map((e, i) => {
          const bits: string[] = [when(e.at), 'policy ' + e.policy]
          if (e.event === 'started') bits.push('running now')
          if (e.again) bits.push(A_AGAIN[e.again] || 'again')
          if (e.decision) bits.push(A_DECISIONS[e.decision] + ', ' + e.comments + ' comment' + (e.comments === 1 ? '' : 's'))
          if (e.merged) bits.push(e.merged + ' duplicate' + (e.merged === 1 ? '' : 's') + ' merged')
          if (e.why) bits.push(e.why)
          const ev = A_EVENTS[e.event] || [e.event, 'neutral' as const]
          return (
            <Stack key={i} row gap={3} align="center" style={{ borderTop: 'var(--ink-border) solid var(--ink-line)', paddingTop: 'var(--ink-space-3)' }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 'var(--ink-weight-strong)' }}>
                  {e.url ? <a href={e.url} target="_blank" rel="noopener">{e.title || e.url}</a> : (e.title || e.key || '')}
                </div>
                <div style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>
                  {bits.map((b, j) => (j === 1 && e.policy ? <span key={j}>{' · policy '}<Mono>{e.policy}</Mono></span> : <span key={j}>{j ? ' · ' : ''}{b}</span>))}
                </div>
              </div>
              <Stack row gap={2} align="center" wrap>
                <Badge tone={ev[1]}>{ev[0]}</Badge>
                {e.run_id && <Button size="s" onClick={() => go('#/reviews/' + e.run_id)}>Review</Button>}
                {e.link && (
                  <a href={e.link} target="_blank" rel="noopener">{'On ' + (e.key && e.key.indexOf('gitlab') === 0 ? 'GitLab' : 'GitHub')}</a>
                )}
              </Stack>
            </Stack>
          )
        })}
      </Stack>
    </Card>
  )
}
