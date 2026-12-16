import { Card, Mono, Stack } from '@ink/react'
import { DIM } from './shared'
import type { Plan, Rejected } from './types'

const ROW = { display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 3fr)', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-2) 0', borderTop: 'var(--ink-border) solid var(--ink-line)' } as const
const FOLD = { borderTop: 'var(--ink-border) solid var(--ink-line)', paddingTop: 'var(--ink-space-2)' } as const
const SUMMARY = { cursor: 'pointer', fontWeight: 'var(--ink-weight-strong)' } as const

const skillLink = (skill: string) => <a href={'#/reviews/routines/skill/' + encodeURIComponent(skill)}><Mono>{skill}</Mono></a>

/** What the hunter chose: the skills that ran, with why and the files they read, and the ones it skipped. */
export function PlanCard({ plan }: { plan: Plan }) {
  const ran = plan.run || []
  const skipped = plan.skipped || []
  return (
    <Card title="The hunter’s plan">
      <Stack gap={2}>
        <span style={DIM}>{ran.length + ' skill' + (ran.length === 1 ? '' : 's') + ' ran, ' + skipped.length + ' skipped.'}</span>
        <div>
          {ran.map(p => (
            <div key={p.skill} style={ROW}>
              {skillLink(p.skill)}
              <Stack gap={1}>
                {p.why && <div>{p.why}</div>}
                <Stack row gap={2} wrap>{(p.files || []).map(f => <Mono key={f}>{f}</Mono>)}</Stack>
              </Stack>
            </div>
          ))}
        </div>
        {skipped.length > 0 && (
          <details style={FOLD}>
            <summary style={SUMMARY}>{'Skipped (' + skipped.length + ')'}</summary>
            {skipped.map(p => (
              <div key={p.skill} style={ROW}>
                {skillLink(p.skill)}
                <span style={DIM}>{p.why || ''}</span>
              </div>
            ))}
          </details>
        )}
      </Stack>
    </Card>
  )
}

/** Findings the checker threw out, folded at the foot of Findings like Skipped in the hunter's plan. */
export function DroppedFold({ rejected }: { rejected: Rejected[] }) {
  return (
    <details style={FOLD}>
      <summary style={SUMMARY}>{'Dropped (' + rejected.length + ')'}</summary>
      <div style={DIM}>What the checker threw out before you saw the findings: wrong files or lines, below the routine’s level, or duplicates.</div>
      {rejected.map((x, i) => (
        <div key={i} style={ROW}>
          <Mono>{x.skill || ''}</Mono>
          <Stack gap={1}>
            {x.title && <div>{x.title}</div>}
            <span style={DIM}>{x.reason || ''}</span>
          </Stack>
        </div>
      ))}
    </details>
  )
}
