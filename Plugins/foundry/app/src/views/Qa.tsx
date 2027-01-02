import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, EmptyState, LevelBadge, Mono, PageHeader, Panel, Progress, Stack, type Level, type Tone } from '@ink/react'
import { api, apiImage, PHONE_RO } from '../api'
import { usePoll, when } from '../lib'
import { go } from '../router'
import { NotOnPhone } from './NotOnPhone'
import { Tester, TesterRun } from './Tester'

/** The QA runs: the tester (Tester.tsx), and the ticket runs, read only. The shapes are those of scripts/counsel_core/qa_runs.py. Everything a run says is data and
 *  is drawn as plain text. */

type Verdict = 'pass' | 'fail' | 'could not check'

interface RunRow {
  id: string; at: number; ticket: string; project: string; commit: string | null; status: string; reason: string | null
  counts: Record<Verdict, number>; findings: number; damaged: boolean
}
interface Step { phase: string; step: string; done: boolean }
interface Criterion {
  id: string; text: string; verdict: Verdict; reason: string | null; observed: string | null; opinion: string | null
  steps: Step[]; evidence: string[]; screenshot: string | null
}
interface Finding {
  status: string; level: string; kind: string; screen: string; what: string; evidence: string
  variants: string[]; also: string[]; screenshot: string | null
  screens?: string[]  // only where one problem was seen on several; `screen` is the first
}
interface Sweep {
  off: boolean
  checked: { screen: string; variant: string; screenshot: string | null; looked: boolean | null }[]
  not_checked: { screen: string | null; variant: string; reason: string }[]
}
interface Run {
  id: string; at: number; ticket: string; project: string; commit: string | null; status: string; reason: string | null
  replayed: { file: string; commit: string | null } | null
  criteria: Criterion[]; findings: Finding[]; sweep: Sweep | null; problems: string[]
  cost: { stopped_at_cap: boolean } | null
}

const DIM: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
/** Ids, paths and evidence have no spaces to break at. */
const WRAP: CSSProperties = { minWidth: 0, overflowWrap: 'anywhere' }
const AS_WRITTEN: CSSProperties = { ...WRAP, whiteSpace: 'pre-wrap' }
const LIST: CSSProperties = { margin: 0, paddingLeft: 'var(--ink-space-5)' }

const VERDICTS: { id: Verdict; label: string; tone: Tone }[] = [
  { id: 'pass', label: 'Pass', tone: 'ok' },
  { id: 'fail', label: 'Fail', tone: 'bad' },
  { id: 'could not check', label: 'Could not check', tone: 'warn' },
]

const fileName = (p: string): string => p.split('/').filter(Boolean).pop() ?? p
/** A ticket given as a file is shown by the file's name. */
const ticketName = (t: string): string => t.startsWith('/') || t.startsWith('~') || (t.includes('/') && t.endsWith('.md')) ? fileName(t) : t
const joined = (...parts: (string | false | null | undefined)[]): string => parts.filter(Boolean).join(' · ')
const count = (n: number, one: string): string => `${n} ${one}${n === 1 ? '' : 's'}`
const shortCommit = (c: string): string => c.slice(0, 12)

const toList = () => go('#/implement/qa')
const toRun = (id: string) => go('#/implement/qa/' + encodeURIComponent(id))

/** The list of QA runs, or one run, by the route's rest after `qa`. */
export function Qa({ rest }: { rest: string[] }) {
  if (PHONE_RO) return <NotOnPhone title="QA runs" />  // no read-only phone is given the QA routes
  if (rest[0] === 'tester' && rest[1]) return <TesterRun id={rest[1]} />
  return rest[0] ? <QaRun id={rest[0]} /> : <QaList />
}

function QaList() {
  const [runs, setRuns] = useState<RunRow[] | null>(null)
  const [error, setError] = useState('')
  usePoll(() => {
    api<{ runs: RunRow[] }>('api/qa/runs').then(d => { setRuns(d.runs); setError('') }).catch((e: Error) => setError(e.message))
  }, 5000)
  return (
    <Stack gap={4} style={WRAP}>
      <PageHeader title="QA" subtitle="Your iOS app, tried or tested against its tickets." />
      <Tester />
      <h2>Ticket runs</h2>
      <span style={DIM}>Tickets tested in the iOS app, in every project, the newest first. Read only.</span>
      {error && <Banner tone="bad">{'Could not read the QA runs: ' + error}</Banner>}
      {!runs && !error && <Progress label="Loading…" />}
      {runs && runs.length === 0 && (
        <EmptyState title="No QA runs yet">A run shows here once it has written its result. Start one with /foundry:run qa in Claude Code.</EmptyState>
      )}
      {runs?.map(r => <RunCard key={r.id} run={r} />)}
    </Stack>
  )
}

function RunCard({ run }: { run: RunRow }) {
  const name = run.damaged ? run.id : ticketName(run.ticket) || run.id
  return (
    <Card title={name} style={WRAP}
      subtitle={joined(run.project, when(run.at), run.commit && 'commit ' + shortCommit(run.commit))}
      aside={run.damaged ? <Badge tone="bad">Damaged</Badge> : undefined}>
      <Stack gap={2}>
        {run.damaged
          ? <span>{'This run is damaged, so its verdicts and findings cannot be shown. ' + (run.reason ?? '')}</span>
          : <>
            <Stack row wrap gap={2} align="center">
              {VERDICTS.map(v => <Badge key={v.id} tone={run.counts[v.id] ? v.tone : 'neutral'}>{`${v.label}: ${run.counts[v.id]}`}</Badge>)}
              <Badge>{count(run.findings, 'finding') + ' recorded'}</Badge>
            </Stack>
            <span style={DIM}>{joined(run.status && 'Status: ' + run.status, run.reason)}</span>
          </>}
        <div><Button onClick={() => toRun(run.id)} aria-label={`Open QA run ${run.id}`}>Open</Button></div>
      </Stack>
    </Card>
  )
}

function QaRun({ id }: { id: string }) {
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let gone = false
    setError('')
    api<Run>('api/qa/run?id=' + encodeURIComponent(id))
      .then(d => { if (!gone) setRun(d) }).catch((e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [id, attempt])

  const back = <Button onClick={toList}>All QA runs</Button>
  if (!run) {
    if (!error) return <Stack gap={3}><Progress label="Loading…" /><div>{back}</div></Stack>
    return (
      <Stack gap={3} style={WRAP}>
        <Banner tone="bad">{'Could not read this QA run: ' + error}</Banner>
        <Stack row wrap gap={2}>{back}<Button onClick={() => setAttempt(n => n + 1)}>Try again</Button></Stack>
      </Stack>
    )
  }

  return (
    <Stack gap={5} style={WRAP}>
      <PageHeader title={ticketName(run.ticket) || 'QA run'}
        subtitle={joined(run.project, when(run.at), run.commit && 'commit ' + shortCommit(run.commit))} actions={back} />
      <Stack gap={2}>
        <span style={DIM}>Run <Mono>{run.id}</Mono>{' · Status: ' + (run.status || 'not recorded')}</span>
        {run.reason && <Banner tone="warn">{run.reason}</Banner>}
        {run.cost?.stopped_at_cap && <Banner tone="warn">This run stopped at its spending cap, so part of it may not have been checked.</Banner>}
        {run.replayed && (
          <span style={DIM}>{`Replayed from the saved file ${fileName(run.replayed.file)}`
            + (run.replayed.commit ? `, saved at commit ${shortCommit(run.replayed.commit)}.` : '.')}</span>
        )}
      </Stack>

      <Part title="Criteria">
        {run.criteria.length === 0 && <span>This run recorded no verdict for any criterion.</span>}
        {run.criteria.map((c, i) => <CriterionCard key={i} run={run.id} criterion={c} />)}
      </Part>

      <Findings run={run.id} findings={run.findings} />
      <NotChecked sweep={run.sweep} />

      <Part title="Problems">
        {run.problems.length === 0
          ? <span style={DIM}>The run recorded no problems.</span>
          : <ul style={LIST}>{run.problems.map((p, i) => <li key={i} style={AS_WRITTEN}>{p}</li>)}</ul>}
      </Part>
    </Stack>
  )
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return <Stack gap={3}><h2>{title}</h2>{children}</Stack>
}

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return <Stack gap={1}><span style={DIM}>{label}</span><div style={WRAP}>{children}</div></Stack>
}

function CriterionCard({ run, criterion: c }: { run: string; criterion: Criterion }) {
  const verdict = VERDICTS.find(v => v.id === c.verdict)!
  return (
    <Card title={c.id || 'Criterion'} style={WRAP} aside={<Badge tone={verdict.tone} dot>{verdict.label}</Badge>}>
      <Stack gap={3}>
        <div style={AS_WRITTEN}>{c.text}</div>
        {c.reason && <Labelled label="Reason"><span style={AS_WRITTEN}>{c.reason}</span></Labelled>}
        <Labelled label="Observed">
          {c.observed === null ? <span style={DIM}>No observation recorded.</span> : <Panel style={AS_WRITTEN}>{c.observed}</Panel>}
        </Labelled>
        <Labelled label="Steps">
          {c.steps.length === 0
            ? <span style={DIM}>No steps recorded.</span>
            : <ol style={LIST}>{c.steps.map((s, i) => (
              <li key={i}>{s.phase && <span style={DIM}>{s.phase + ': '}</span>}{s.step}{!s.done && <> <Badge tone="warn">Not done</Badge></>}</li>
            ))}</ol>}
        </Labelled>
        {c.evidence.length > 0 && (
          <Labelled label="Evidence">
            <ul style={LIST}>{c.evidence.map((e, i) => <li key={i} style={AS_WRITTEN}>{e}</li>)}</ul>
          </Labelled>
        )}
        {c.opinion && (
          <Labelled label="The model’s opinion, not a verdict"><Panel style={AS_WRITTEN}>{c.opinion}</Panel></Labelled>
        )}
        <Shot run={run} file={c.screenshot} alt={`Screenshot for criterion ${c.id}`} />
      </Stack>
    </Card>
  )
}

const isLevel = (l: string): l is Level => l === 'critical' || l === 'medium' || l === 'low'

/** A run writes its levels capitalised; a level Ink does not know is shown as written. */
function FindingLevel({ level }: { level: string }) {
  const known = level.toLowerCase()
  if (isLevel(known)) return <LevelBadge level={known} />
  return level ? <Badge>{level}</Badge> : null
}

function Findings({ run, findings }: { run: string; findings: Finding[] }) {
  const groups = [
    { title: 'Proven', list: findings.filter(f => f.status === 'proven') },
    { title: 'Suspected', list: findings.filter(f => f.status === 'suspected') },
    { title: 'Other', list: findings.filter(f => f.status !== 'proven' && f.status !== 'suspected') },
  ].filter(g => g.list.length > 0)
  return (
    <Part title="Findings">
      {groups.length === 0 && <span>This run records no findings. That does not show the app has none.</span>}
      {groups.map(g => (
        <Stack key={g.title} gap={3}>
          <h3>{`${g.title} (${g.list.length})`}</h3>
          {g.list.map((f, i) => (
            <Card key={i} style={WRAP} title={f.what} subtitle={joined(f.screens?.join(', ') ?? f.screen, f.kind)}
              aside={<FindingLevel level={f.level} />}>
              <Stack gap={3}>
                <div><Badge tone={f.status === 'proven' ? 'bad' : 'warn'}>{f.status || 'Status not recorded'}</Badge></div>
                {f.evidence && <Labelled label="Evidence"><span style={AS_WRITTEN}>{f.evidence}</span></Labelled>}
                {f.variants.length > 0 && <Labelled label="Seen on">{f.variants.join(', ')}</Labelled>}
                {f.also.length > 0 && (
                  <Labelled label="Also"><ul style={LIST}>{f.also.map((a, n) => <li key={n} style={AS_WRITTEN}>{a}</li>)}</ul></Labelled>
                )}
                <Shot run={run} file={f.screenshot} alt={`Screenshot for the finding: ${f.what}`} />
              </Stack>
            </Card>
          ))}
        </Stack>
      ))}
    </Part>
  )
}

/** What the sweep left out. It never says a screen is fine: only what is recorded as not checked or not looked at. */
function NotChecked({ sweep }: { sweep: Sweep | null }) {
  if (!sweep) {
    return (
      <Part title="Not checked">
        <Banner tone="warn">This run has no sweep record, so no screen is recorded as checked on other sizes or appearances.</Banner>
      </Part>
    )
  }
  const unseen = sweep.checked.filter(c => c.looked !== true)
  return (
    <Part title="Not checked">
      {sweep.off && <Banner tone="warn">The sweep was turned off for this run: other sizes and appearances were not swept.</Banner>}
      {!sweep.off && <span style={DIM}>{`The sweep records ${count(sweep.checked.length, 'screen view')} as swept. Screens it did not reach are not covered.`}</span>}
      {sweep.not_checked.length > 0 && (
        <Card title={`Not checked by the sweep (${sweep.not_checked.length})`} style={WRAP}>
          <ul style={LIST}>{sweep.not_checked.map((n, i) => (
            <li key={i}>{joined(n.screen, n.variant)}{n.reason && <span style={DIM}>{': ' + n.reason}</span>}</li>
          ))}</ul>
        </Card>
      )}
      {unseen.length > 0 && (
        <Card title={`No model is recorded as looking at these (${unseen.length})`} style={WRAP}
          subtitle="Their screenshots were not checked for text that is cut off or unreadable.">
          <ul style={LIST}>{unseen.map((c, i) => <li key={i}>{joined(c.screen, c.variant)}</li>)}</ul>
        </Card>
      )}
    </Part>
  )
}

/** A screenshot of the run, fetched only once its place is on screen. */
function Shot({ run, file, alt }: { run: string; file: string | null; alt: string }) {
  const place = useRef<HTMLDivElement>(null)
  const [seen, setSeen] = useState(false)
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [large, setLarge] = useState(false)

  useEffect(() => {
    const el = place.current
    if (!el || seen) return
    const watch = new IntersectionObserver(entries => { if (entries.some(e => e.isIntersecting)) setSeen(true) })
    watch.observe(el)
    return () => watch.disconnect()
  }, [seen])

  useEffect(() => {
    if (!seen || !file) return
    let gone = false
    apiImage(`api/qa/shot?id=${encodeURIComponent(run)}&file=${encodeURIComponent(file)}`)
      .then(u => { if (!gone) setUrl(u) }).catch((e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [seen, run, file])

  if (!file) return <span style={DIM}>No screenshot is available.</span>
  return (
    <div ref={place} style={WRAP}>
      {error ? <Banner tone="bad">{'Could not load the screenshot: ' + error}</Banner>
        : !url ? <Progress label="Loading screenshot…" />
          : <Stack gap={2} align="flex-start">
            <img src={url} alt={alt} style={{
              width: large ? '100%' : 'min(100%, calc(var(--ink-space-8) * 6))', height: 'auto',
              border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-m)',
            }} />
            <Button aria-pressed={large} onClick={() => setLarge(l => !l)}>{large ? 'Smaller screenshot' : 'Larger screenshot'}</Button>
          </Stack>}
    </div>
  )
}
