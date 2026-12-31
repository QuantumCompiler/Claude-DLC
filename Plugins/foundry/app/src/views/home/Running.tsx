import { useEffect } from 'react'
import { Badge, Banner, Button, Card, Grid, LinkCard, Mono, Progress, Section, type RunRow } from '@ink/react'
import { PHONE, PHONE_RO } from '../../api'
import { runHash } from '../Builds'
import { progressPct, progressText, useSessionState, when, whenIso } from '../../lib'
import { go } from '../../router'
import type { RunningRow } from './types'

interface Starting { at: number; title?: string; subtitle?: string }

function parseStarting(raw: string): Starting | null {
  try {
    const v: unknown = JSON.parse(raw)
    return v && typeof v === 'object' && typeof (v as Starting).at === 'number' ? (v as Starting) : null
  } catch {
    return null
  }
}

const dim = { color: 'var(--ink-text-dim)' } as const

function RunningCard({ r }: { r: RunningRow }) {
  return (
    <LinkCard href={'#/reviews/' + r.run_id} title={r.what.title} subtitle={r.what.subtitle}
      aside={<span style={{ ...dim, fontSize: 'var(--ink-text-s)' }}>{'started ' + when(r.started_at).replace(/^Today, /, '')}</span>}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)' }}>
        <Mono>{r.repo}</Mono>
        <span style={dim}>Routine {r.inputs && r.inputs.routine ? <Mono>{r.inputs.routine}</Mono> : null}</span>
        <Progress label={progressText(r)} value={progressPct(r) / 100} />
      </div>
    </LinkCard>
  )
}

function BuildCard({ r }: { r: RunRow }) {
  return (
    <LinkCard href={runHash(r)} title={r.title} subtitle={r.kind === 'port' ? 'Port' : 'Implementation'}
      aside={<span style={{ ...dim, fontSize: 'var(--ink-text-s)' }}>{'started ' + whenIso(r.started).replace(/^Today, /, '')}</span>}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)' }}>
        <Mono>{r.name || 'unknown'}</Mono>
        <Progress label="Running" />
      </div>
    </LinkCard>
  )
}

/** "Running now": the implementations and ports running, the review being prepared, and a card per running review. `rows` is null after an error. */
export function Running({ rows, builds = [], error, newPrimary }: { rows: RunningRow[] | null; builds?: RunRow[]; error: string; newPrimary: boolean }) {
  const [raw, setRaw] = useSessionState('cr-starting')
  const parsed = raw ? parseStarting(raw) : null
  const list = rows || []
  // The starting card goes after three minutes, or once the review it announced shows among the running ones.
  const stale = parsed !== null && (Date.now() - parsed.at > 180000 || list.some(r => r.started_at * 1000 >= parsed.at - 5000))
  useEffect(() => {
    if (raw && (parsed === null || stale)) setRaw('')
  }, [raw, parsed, stale, setRaw])
  const starting = parsed && !stale ? parsed : null

  return (
    <Section title="Running now">
      {/* In their own row, which wraps: "New implementation" and "New review" side by side do not fit a phone's width. */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--ink-space-2)' }}>
        {!PHONE && <Button icon="plus" onClick={() => go('#/implement/new')}>New implementation</Button>}
        {!PHONE_RO && <Button variant={newPrimary ? 'primary' : 'secondary'} icon="plus" onClick={() => go('#/reviews/new')}>New review</Button>}
      </div>
      {error && <Banner tone="bad">{'Could not read the reviews: ' + error}</Banner>}
      {starting && (
        <Grid>
          <StartingCard title={starting.title + (starting.subtitle ? ' — ' + starting.subtitle : '')} />
        </Grid>
      )}
      {!error && list.length === 0 && builds.length === 0 && !starting && <p style={dim}>No implementation or review is running.</p>}
      {(list.length > 0 || builds.length > 0) && (
        <Grid>
          {builds.map(b => <BuildCard key={b.session + b.run} r={b} />)}
          {list.map(r => <RunningCard key={r.run_id} r={r} />)}
        </Grid>
      )}
    </Section>
  )
}

function StartingCard({ title }: { title: string }) {
  return (
    <Card title={title} aside={<Badge tone="accent">Starting…</Badge>}>
      <span style={dim}>The review is being prepared; it shows here as it runs.</span>
    </Card>
  )
}
