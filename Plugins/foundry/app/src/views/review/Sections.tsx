import type { CSSProperties, ReactNode } from 'react'
import { Badge, Code, Mono, Stack, type Tone } from '@ink/react'
import { PHONE_RO } from '../../api'
import { CHECK } from '../routines/shared'
import { canPost, DIM, LABEL, SPACER, skillNames, type Save } from './shared'
import { Snippet } from './Snippet'
import type { Finding, Review, Spot, Triage } from './types'

const SPOT: CSSProperties = { border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-m)', padding: 'var(--ink-space-2) var(--ink-space-3)' }
const CHOSEN: CSSProperties = { borderColor: 'var(--ink-accent)' }
const HEAD: CSSProperties = { display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 'var(--ink-space-2)' }

/** A titled part of a finding's body. */
export function Sec({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <Stack gap={2}>
        <div style={LABEL}>{title}</div>
        {children}
      </Stack>
    </section>
  )
}

const spotLabel = (l: Spot): string => l.file + ':' + (l.start_line === l.end_line ? l.start_line : l.start_line + '–' + l.end_line)

/** Why it's real: the reviewer's points, then every code spot behind the finding. You pick the one the
 *  comment sits on; the first (the flagged lines) unless you pick another. */
export function EvidenceSection({ r, x, t, locked, save }: { r: Review; x: Finding; t: Triage; locked: boolean; save: Save }) {
  const points = Array.isArray(x.evidence) ? x.evidence : x.evidence ? [x.evidence] : []
  const locs: Spot[] = x.locations && x.locations.length ? x.locations
    : [{ file: x.file, start_line: x.start_line, end_line: x.end_line, why: '', snippet: x.snippet, in_diff: x.in_diff }]
  const chosen = t.anchor || 0
  const many = locs.length > 1
  const where = canPost(r) ? 'the comment' : 'the report'
  return (
    <Sec title="Evidence">
      {points.length > 0 && <ul style={{ margin: 0, paddingLeft: 'var(--ink-space-5)' }}>{points.map((p, i) => <li key={i}>{p}</li>)}</ul>}
      {!PHONE_RO && many && <span style={DIM}>{locked ? 'Claude picks which of these ' + where + ' points at.' : 'Pick the lines ' + where + ' points at. The first is used unless you pick another.'}</span>}
      <Stack gap={2}>
        {locs.map((l, i) => {
          const on = i === chosen && !locked
          const head = (
            <>
              {!PHONE_RO && many && (
                <input type="radio" style={CHECK} name={'spot-' + x.id} checked={on} disabled={locked}
                  onChange={() => { save(x.id, { anchor: i }).catch((e: Error) => alert(e.message)) }} />
              )}
              <Mono>{spotLabel(l)}</Mono>
              {l.why && <span style={DIM}>{l.why}</span>}
              <span style={SPACER} />
              {i === 0 && <Badge>flagged</Badge>}
              {l.in_diff === false && canPost(r) && <Badge>outside the changes: goes in the review comment</Badge>}
              {l.in_diff === false && !canPost(r) && <Badge>outside the changes</Badge>}
              {many && on && <Badge tone="ok">{canPost(r) ? 'comment here' : 'used'}</Badge>}
            </>
          )
          return (
            <div key={i} style={{ ...SPOT, ...(on ? CHOSEN : null) }}>
              <Stack gap={2}>
                {many ? <label style={HEAD}>{head}</label> : <div style={HEAD}>{head}</div>}
                <Snippet sn={l.snippet} label={'Code at ' + spotLabel(l)} />
              </Stack>
            </div>
          )
        })}
      </Stack>
    </Sec>
  )
}

const CONFIDENCE: Record<string, Tone> = { high: 'ok', medium: 'warn', low: 'neutral' }

/** What the reviewer found around the change, and how sure they are. */
export function ContextSection({ x }: { x: Finding }) {
  return (
    <Sec title="Reviewer Context">
      {x.beyond_diff && <p style={{ margin: 0 }}>{x.beyond_diff}</p>}
      <Stack row gap={2} align="center" wrap>
        <Badge tone={CONFIDENCE[x.confidence || ''] || 'neutral'}>{'confidence: ' + x.confidence}</Badge>
        <span style={DIM}>{'found by ' + skillNames(x)}</span>
        {x.in_diff === false && <span style={DIM}>· outside the changed lines</span>}
      </Stack>
    </Sec>
  )
}

/** The suggested fix, chosen like the comment's spot: leave it out (the default) or include it. */
export function FixSection({ r, x, t, locked, save }: { r: Review; x: Finding; t: Triage; locked: boolean; save: Save }) {
  const where = canPost(r) ? 'the comment' : 'the report'
  const on = !!t.include_fix
  if (PHONE_RO) {
    return (
      <Sec title="Suggested fix">
        {!locked && <span style={DIM}>{on ? 'Included in ' + where + '.' : 'Left out of ' + where + '.'}</span>}
        <Code text={x.fix} label="Suggested fix" />
      </Sec>
    )
  }
  return (
    <Sec title="Suggested fix">
      <span style={DIM}>{locked ? 'Claude decides whether the fix goes in ' + where + '.' : 'Choose whether the fix goes in ' + where + '. It’s left out unless you include it.'}</span>
      <Stack gap={2}>
        {[false, true].map(want => {
          const chosen = want === on && !locked
          return (
            <div key={String(want)} style={{ ...SPOT, ...(chosen ? CHOSEN : null) }}>
              <Stack gap={2}>
                <label style={HEAD}>
                  <input type="radio" style={CHECK} name={'fix-' + x.id} checked={chosen} disabled={locked}
                    onChange={() => { save(x.id, { include_fix: want }).catch((e: Error) => alert(e.message)) }} />
                  <strong>{want ? 'Include this fix' : 'Leave the fix out'}</strong>
                  <span style={SPACER} />
                  {chosen && <Badge tone="ok">{want ? 'in ' + where : 'no fix'}</Badge>}
                </label>
                {want && <Code text={x.fix} label="Suggested fix" />}
              </Stack>
            </div>
          )
        })}
      </Stack>
    </Sec>
  )
}
