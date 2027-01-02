import { useEffect, useState, type CSSProperties } from 'react'
import { Badge, Banner, Button, Card, Progress, Select, Stack, TextField, Toggle } from '@ink/react'
import { api, apiImage, apiPost, PHONE } from '../api'
import { usePoll, when } from '../lib'
import { go } from '../router'

/** Try an app: the tester, started and stopped here. The shapes are those of scripts/counsel_core/qa_tester.py.
 *  Everything a run says repeats text from the app: it is data and is drawn as plain text. A phone only looks. */

interface Project { id: string; name: string; folder: string }
interface Seen { kind: string; title: string; times: boolean[] }
interface Live {
  project: string; name: string; request: string; started: number; running: boolean; stopping: boolean
  phase: string | null; steps: number; log: string[]; problems: Seen[]; untried: number; limit: string | null
  screenshot: string | null; report: string | null; end: null | { status: string; reason: string | null }
}
interface Row { id: string; when: number; project: string | null; request: string; ended: string; steps: number; minutes: number; problems: number }
interface Detail {
  id: string; project: string | null; commit: string | null; request: string; ended: string; steps: number; minutes: number
  problems: { number: number; kind: string; title: string; detail: string; times: boolean[]; steps: string[]; screenshot: string | null }[]
  untried: string[]; refused: string[]
}

const DIM: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
const WRAP: CSSProperties = { minWidth: 0, overflowWrap: 'anywhere' }
const LIST: CSSProperties = { margin: 0, paddingLeft: 'var(--ink-space-5)' }
const KINDS: Record<string, string> = { broken: 'Broken', odd: 'Looks odd', untried: 'Seen but not tried' }
const count = (n: number, one: string): string => `${n} ${one}${n === 1 ? '' : 's'}`

/** As the report says it: broken or odd only when it was there both times it was tried again. */
function said(p: { kind: string; times: boolean[] }): string {
  if (p.kind === 'untried') return KINDS.untried
  const name = KINDS[p.kind] ?? p.kind
  if (p.times.length === 2 && p.times.every(Boolean)) return name
  return p.times.length ? `${name}, seen ${p.times.filter(Boolean).length} of ${p.times.length} times again` : `${name}, not tried again yet`
}

/** A screenshot of the app under test, fetched again when its name changes. */
function Screen({ run, file, alt }: { run: string; file: string; alt: string }) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let gone = false
    apiImage(`api/tester/shot?id=${encodeURIComponent(run)}&file=${encodeURIComponent(file)}`)
      .then(u => { if (!gone) { setUrl(u); setError('') } }).catch((e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [run, file])
  if (error) return <Banner tone="bad">{'Could not load the screenshot: ' + error}</Banner>
  if (!url) return <Progress label="Loading screenshot…" />
  return <img src={url} alt={alt} style={{
    width: 'min(100%, calc(var(--ink-space-8) * 5))', height: 'auto', alignSelf: 'flex-start',
    border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-m)',
  }} />
}

export function Tester() {
  const [projects, setProjects] = useState<Project[] | null>(null)
  const [notice, setNotice] = useState('')
  const [live, setLive] = useState<Live | null>(null)
  const [runs, setRuns] = useState<Row[]>([])
  const [error, setError] = useState('')
  const loadState = () => { api<{ run: Live | null }>('api/tester/state').then(d => setLive(d.run)).catch((e: Error) => setError(e.message)) }
  const loadRuns = () => { api<{ runs: Row[] }>('api/tester/runs').then(d => setRuns(d.runs)).catch((e: Error) => setError(e.message)) }
  useEffect(() => {
    api<{ projects: Project[]; notice: string }>('api/tester/projects')
      .then(d => { setProjects(d.projects); setNotice(d.notice) }).catch((e: Error) => setError(e.message))
  }, [])
  usePoll(loadState, 2000)
  usePoll(loadRuns, 5000)
  const done = runs.filter(r => !(live?.running && r.id === live.report))  // the one going is shown above

  return (
    <Stack gap={4} style={WRAP}>
      <h2>Try an app</h2>
      {error && <Banner tone="bad">{error}</Banner>}
      {live?.running && <LiveCard live={live} changed={loadState} />}
      {live && !live.running && <Ended live={live} />}
      {PHONE ? <span style={DIM}>The tester is started and stopped on your Mac.</span>
        : !live?.running && projects && <Start projects={projects} notice={notice} started={() => { setError(''); loadState() }} />}
      {done.length > 0 && (
        <Stack gap={3}>
          <h2>Tester runs</h2>
          {done.map(r => (
            <Card key={r.id} title={r.request} style={WRAP} subtitle={[r.project, when(r.when)].filter(Boolean).join(' · ')}
              aside={<Badge tone={r.problems ? 'warn' : 'neutral'}>{count(r.problems, 'problem')}</Badge>}>
              <Stack gap={2}>
                <span style={DIM}>{`${count(r.steps, 'step')} in ${r.minutes} min. Ended: ${r.ended}.`}</span>
                <div><Button aria-label={`Open tester run ${r.id}`} onClick={() => go('#/implement/qa/tester/' + encodeURIComponent(r.id))}>Open</Button></div>
              </Stack>
            </Card>
          ))}
        </Stack>
      )}
    </Stack>
  )
}

function Start({ projects, notice, started }: { projects: Project[]; notice: string; started: () => void }) {
  const [project, setProject] = useState('')
  const [request, setRequest] = useState('')
  const [signIn, setSignIn] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [made, setMade] = useState(false)
  const [ask, setAsk] = useState<null | { ask: string; line: string; yes: string[] }>(null)
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState('')
  const chosen = projects.some(p => p.id === project) ? project : projects[0]?.id ?? ''

  if (!projects.length) {
    return <Card title="No project to try" style={WRAP}><span>Open Foundry from your app’s folder with /foundry:info open.</span></Card>
  }
  const send = (yes: string[]) => {
    setBusy(true)
    setRefused('')
    apiPost<{ status: string; ask?: string; line?: string }>('api/tester/start', {
      project: chosen, request: request.trim() || 'test it', yes,
      account: signIn ? { email, password, made_for_this: made } : null,
    }).then(r => {
      if (r.status === 'ask') setAsk({ ask: r.ask!, line: r.line!, yes })
      else { setAsk(null); setPassword(''); started() }
    }).catch((e: Error) => { setAsk(null); setRefused(e.message) }).finally(() => setBusy(false))
  }
  const ready = !busy && (!signIn || (!!email && !!password && made))

  return (
    <Card title="Start the tester" style={WRAP} subtitle="Claude uses your app in a simulator of its own, like a person would.">
      <Stack gap={3}>
        <span style={DIM}>{notice}</span>
        <Select label="Project" value={chosen} onChange={e => { setProject(e.target.value); setAsk(null) }}
          options={projects.map(p => ({ value: p.id, label: `${p.name} (${p.folder})` }))} />
        <TextField label="What to try" placeholder="test it" maxLength={600} value={request} onChange={e => setRequest(e.target.value)}
          hint="For example: try signing up. Empty means test it." />
        <Toggle checked={signIn} onChange={setSignIn} label="Try signing in with a test account" />
        {signIn && (
          <Stack gap={2}>
            <TextField label="Test account email" autoComplete="off" value={email} onChange={e => setEmail(e.target.value)} />
            <TextField label="Test account password" type="password" autoComplete="new-password" value={password}
              onChange={e => setPassword(e.target.value)} hint="Never your real password for anything. It is not saved." />
            <Toggle checked={made} onChange={setMade} label="I made this account for testing" />
          </Stack>
        )}
        {refused && <Banner tone="bad">{refused}</Banner>}
        {busy && <Progress label="Checking what the run needs…" />}
        {ask ? (
          <Stack gap={2}>
            <Banner tone="warn">{ask.line}</Banner>
            <Stack row wrap gap={2}>
              <Button variant="primary" disabled={!ready} onClick={() => send([...ask.yes, ask.ask])}>Yes, start</Button>
              <Button variant="quiet" onClick={() => setAsk(null)}>Cancel</Button>
            </Stack>
          </Stack>
        ) : <div><Button variant="primary" disabled={!ready} onClick={() => send([])}>Start</Button></div>}
      </Stack>
    </Card>
  )
}

/** A note of something seen and not tried is not a problem. */
const problems = (list: Seen[]): Seen[] => list.filter(p => p.kind !== 'untried')

function Problems({ list }: { list: Seen[] }) {
  return (
    <Stack gap={1}>
      <h3>{`Problems so far (${list.length})`}</h3>
      {list.length === 0 ? <span style={DIM}>None yet. That does not show the app has none.</span>
        : <ol style={LIST}>{list.map((p, i) => <li key={i}>{p.title + ' '}<span style={DIM}>{said(p)}</span></li>)}</ol>}
    </Stack>
  )
}

function LiveCard({ live, changed }: { live: Live; changed: () => void }) {
  const [refused, setRefused] = useState('')
  const stop = () => { apiPost('api/tester/stop', {}).then(changed).catch((e: Error) => setRefused(e.message)) }
  const phase = live.stopping ? 'Stopping: deleting its simulator…'
    : live.phase === 'running' ? `Step ${live.steps}`
      : live.phase === 'building' ? 'Building the app and making a simulator…' : 'Starting Claude…'
  return (
    <Card title={live.name} subtitle={live.request} style={WRAP} aside={<Badge tone="warn" dot>Running</Badge>}>
      <Stack gap={3}>
        <Progress label={phase} />
        {live.limit && <span style={DIM}>{`Finishing: ${live.limit}.`}</span>}
        {live.report && live.screenshot && <Screen run={live.report} file={live.screenshot} alt="The app, as the tester last saw it" />}
        {live.log.length > 0 && <ul style={LIST}>{live.log.slice(-5).map((l, i) => <li key={i}>{l}</li>)}</ul>}
        <Problems list={problems(live.problems)} />
        {refused && <Banner tone="bad">{refused}</Banner>}
        {!PHONE && <div><Button disabled={live.stopping} onClick={stop}>Stop</Button></div>}
      </Stack>
    </Card>
  )
}

function Ended({ live }: { live: Live }) {
  const end = live.end
  return (
    <Card title={'Last run: ' + live.name} subtitle={live.request} style={WRAP}
      aside={<Badge tone={end?.status === 'could not run' ? 'bad' : 'neutral'}>{end?.status ?? 'ended'}</Badge>}>
      <Stack gap={2}>
        {end?.reason && <span>{end.reason}</span>}
        <span style={DIM}>{`${count(live.steps, 'step')}, ${count(problems(live.problems).length, 'problem')}. Nothing here is a pass.`}</span>
        {live.report && <div><Button onClick={() => go('#/implement/qa/tester/' + encodeURIComponent(live.report!))}>Open the results</Button></div>}
      </Stack>
    </Card>
  )
}

export function TesterRun({ id }: { id: string }) {
  const [run, setRun] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let gone = false
    api<Detail>('api/tester/run?id=' + encodeURIComponent(id))
      .then(d => { if (!gone) { setRun(d); setError('') } }).catch((e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [id])
  const back = <Button onClick={() => go('#/implement/qa')}>All QA runs</Button>
  if (!run) return <Stack gap={3}>{error ? <Banner tone="bad">{error}</Banner> : <Progress label="Loading…" />}<div>{back}</div></Stack>
  return (
    <Stack gap={4} style={WRAP}>
      <div>{back}</div>
      <h2>{run.request}</h2>
      <span style={DIM}>{[run.project, run.commit && 'commit ' + run.commit.slice(0, 12), `${count(run.steps, 'step')} in ${run.minutes} min`, 'Ended: ' + run.ended].filter(Boolean).join(' · ')}</span>
      <Banner tone="warn">Nothing here is a pass. An app with no problems listed has not been shown to be good.</Banner>
      {run.problems.length === 0 && <span>No problems were written down.</span>}
      {run.problems.map(p => (
        <Card key={p.number} title={p.title} style={WRAP} aside={<Badge tone={p.kind === 'broken' ? 'bad' : 'warn'}>{said(p)}</Badge>}>
          <Stack gap={3}>
            {p.detail && <span>{p.detail}</span>}
            {p.screenshot && <Screen run={run.id} file={p.screenshot} alt={'Screenshot for problem ' + p.number} />}
            {p.kind !== 'untried' && p.steps.length > 0 && (
              <details>
                <summary style={{ cursor: 'pointer' }}>To see it again, from a fresh start</summary>
                <ul style={LIST}>{p.steps.map((s, i) => <li key={i}>{s}</li>)}</ul>
              </details>
            )}
          </Stack>
        </Card>
      ))}
      {([['Controls seen and not tried', run.untried], ['Not done, by the careful limits or because it could not be', run.refused]] as const).map(([title, list]) => (
        list.length > 0 && (
          <details key={title}>
            <summary style={{ cursor: 'pointer' }}>{`${title} (${list.length})`}</summary>
            <ul style={LIST}>{list.map((x, i) => <li key={i}>{x}</li>)}</ul>
          </details>
        )
      ))}
    </Stack>
  )
}
