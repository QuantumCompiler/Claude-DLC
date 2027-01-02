import { useEffect, useState, type CSSProperties } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, PageHeader, Progress, Stack, type Tone } from '@ink/react'
import { api, apiImage, apiPost, PHONE } from '../api'
import { usePoll, when } from '../lib'

/** The saved QA tests of every project. The shapes are those of scripts/counsel_core/qa_tests.py. Everything in them
 *  is data and is drawn as plain text. A phone only looks. */

interface Pass { when: string; commit: string }
interface Test { id?: string; screen?: string; text?: string; steps: string[]; last_pass: Pass | null }
interface Group {
  commit: string | null; saved_at: string | null; problem: string | null; tests: Test[]
  left_out?: { id: string; text: string; reason: string }[]
}
interface Counts { pass: number; fail: number; could_not_check: number }
interface Last extends Counts { when: string; commit: string; kind: string; status: string; screens: Counts | null }
interface Ticket {
  ticket: string; criteria: Group | null; screens: Group | null; shot: boolean; last: Last | null
  mine: boolean; from_project: boolean; differs: boolean; use: 'mine' | 'project' | null
  other: { criteria: Group | null; screens: Group | null } | null
}
/** What saving into the project would do, or did. */
interface SaveFile { ticket: string; path: string; state: string; reason?: string; content?: string; diff?: string; held_back: string[] }
interface Saving { status?: string; line?: string; seen?: string; files?: SaveFile[]; written?: string[] }
interface SavedProblem {
  name: string; title: string | null; source: string; expects: string | null; steps: number | null
  commit: string | null; saved_at: string | null; problem: string | null
  last: { when: string; status: string; reason: string | null } | null
}
interface Project {
  id: string; name: string; folder: string | null; gone: boolean; tickets: Ticket[]; removed: string[]
  problem: string | null; saved_problems: SavedProblem[]
}
interface RunState {
  project: string; ticket: string; yes: string[]; running: boolean
  result: null | {
    status: string; reason: string | null; ask?: string | null; line?: string | null
    tickets?: { ticket: string; status: string; reason: string | null }[]
    problems?: { name: string; title: string | null; status: string; reason: string | null }[]
  }
}
interface Answer { projects: Project[]; screen_tests_mean: string; run: RunState | null }

const DIM: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
const WRAP: CSSProperties = { minWidth: 0, overflowWrap: 'anywhere' }
const LIST: CSSProperties = { margin: 0, paddingLeft: 'var(--ink-space-5)' }
const tone = (s: string): Tone => s === 'pass' ? 'ok' : s === 'fail' || s === 'still there' ? 'bad' : s === 'gone' ? 'neutral' : 'warn'
const at = (iso: string): string => when(Date.parse(iso) / 1000)
const short = (c: string | null | undefined): string => (c ?? '').slice(0, 12)

type Act = (path: string, body: Record<string, unknown>) => Promise<Saving>

export function Tests() {
  const [data, setData] = useState<Answer | null>(null)
  const [error, setError] = useState('')
  const [refused, setRefused] = useState('')
  const load = () => {
    api<Answer>('api/tests').then(d => { setData(d); setError('') }).catch((e: Error) => setError(e.message))
  }
  usePoll(load, 4000)

  const act: Act = (path, body) => {
    setRefused('')
    return apiPost<Saving>(path, body)
      .then(r => { load(); return r })
      .catch((e: Error) => { setRefused(e.message); load(); return {} })
  }
  const run = data?.run ?? null

  return (
    <Stack gap={4} style={WRAP}>
      <PageHeader title="Tests" subtitle="The saved QA tests of each project. Running them again calls no model and costs nothing." />
      {error && <Banner tone="bad">{'Could not read the tests: ' + error}</Banner>}
      {refused && <Banner tone="bad">{refused}</Banner>}
      {!data && !error && <Progress label="Loading…" />}
      {data && run && <RunCard run={run} projects={data.projects} act={act} />}
      {data && data.projects.length === 0 && (
        <EmptyState title="No saved tests yet">A good QA run saves its tests. Start one with /foundry:run qa in Claude Code.</EmptyState>
      )}
      {data?.projects.map(p => <ProjectPart key={p.id} project={p} means={data.screen_tests_mean} busy={!!run?.running} act={act} />)}
    </Stack>
  )
}

/** The run that is going, or how the last one ended. What it asks first is asked here. */
function RunCard({ run, projects, act }: { run: RunState; projects: Project[]; act: Act }) {
  const name = projects.find(p => p.id === run.project)?.name ?? 'a project'
  const what = (run.ticket === 'all' ? 'All tests' : run.ticket === 'problems' ? 'Saved problems'
    : run.ticket.startsWith('bug-') ? 'Saved problem ' + run.ticket : 'Ticket ' + run.ticket) + ' of ' + name
  if (run.running) return <Card title={what} style={WRAP}><Progress label="Running… it builds the app and uses a simulator of its own." /></Card>
  const r = run.result
  if (!r) return null
  if (r.status === 'ask') {
    return (
      <Card title={what} style={WRAP}>
        <Stack gap={3}>
          <Banner tone="warn">{r.line ?? 'This run asks something first.'}</Banner>
          {PHONE ? <span style={DIM}>Answer this on your Mac.</span> : r.ask === 'copy' ? <span style={DIM}>Choose a copy on the ticket below, then run again.</span> : (
            <div>
              <Button variant="primary" onClick={() => act('api/tests/run', { project: run.project, ticket: run.ticket, yes: [...run.yes, r.ask] })}>
                Yes, run it
              </Button>
            </div>
          )}
        </Stack>
      </Card>
    )
  }
  return (
    <Card title={what} style={WRAP} aside={<Badge tone={tone(r.status)} dot>{r.status}</Badge>}>
      <Stack gap={2}>
        {r.reason && <span>{r.reason}</span>}
        {r.tickets?.map(t => (
          <span key={t.ticket}>{'Ticket ' + t.ticket + ': ' + t.status + (t.reason ? '. ' + t.reason : '')}</span>
        ))}
        {r.problems?.map(x => (
          <span key={x.name}>{(x.title ?? x.name) + ': ' + x.status + (x.reason ? '. ' + x.reason : '')}</span>
        ))}
      </Stack>
    </Card>
  )
}

function ProjectPart({ project: p, means, busy, act }: { project: Project; means: string; busy: boolean; act: Act }) {
  const controls = !PHONE && !p.gone
  return (
    <Stack gap={3}>
      <Stack row wrap gap={2} align="center">
        <h2>{p.name}</h2>
        {p.gone && <Badge tone="warn">Folder gone</Badge>}
        {controls && p.tickets.length > 0 && (
          <Button size="s" disabled={busy} onClick={() => act('api/tests/run', { project: p.id, ticket: 'all' })}>Run all</Button>
        )}
      </Stack>
      {controls && p.tickets.some(t => t.mine) && <SaveToProject project={p.id} ticket="all" busy={busy} act={act} />}
      {p.folder && !PHONE && <span style={DIM}><Mono>{p.folder}</Mono></span>}
      {p.gone && <Banner tone="warn">This project’s folder can’t be found, so its tests can be read here but not run or removed.</Banner>}
      {p.problem && <Banner tone="bad">{p.problem}</Banner>}
      {p.tickets.map(t => <TicketCard key={t.ticket} project={p.id} ticket={t} means={means} controls={controls} busy={busy} act={act} />)}
      {p.saved_problems.length > 0 && <SavedProblems project={p} controls={controls} busy={busy} act={act} />}
      {p.removed.map(key => (
        <Stack key={key} row wrap gap={2} align="center">
          <span style={DIM}>{'The tests of ticket ' + key + ' were removed. They are kept.'}</span>
          {controls && <Button size="s" disabled={busy} onClick={() => act('api/tests/back', { project: p.id, ticket: key })}>Bring back</Button>}
        </Stack>
      ))}
    </Stack>
  )
}

/** The tester's problems saved as tests. A replay says still there, gone or could not check, never passed. */
function SavedProblems({ project: p, controls, busy, act }: { project: Project; controls: boolean; busy: boolean; act: Act }) {
  const run = (ticket: string) => { act('api/tests/run', { project: p.id, ticket }) }
  return (
    <Stack gap={3}>
      <Stack row wrap gap={2} align="center">
        <h3>Saved problems</h3>
        {controls && <Button size="s" disabled={busy} onClick={() => run('problems')}>Run all saved problems</Button>}
      </Stack>
      {p.saved_problems.map(x => (
        <Card key={x.name} title={x.title ?? x.name} style={WRAP} subtitle={x.name + (x.source === 'project' ? ' · from the project' : '')}
          aside={x.last ? <Badge tone={tone(x.last.status)} dot>{x.last.status}</Badge> : undefined}>
          <Stack gap={2}>
            {x.problem && <Banner tone="bad">{'This file is damaged: ' + x.problem}</Banner>}
            <span style={DIM}>
              {x.last ? `Last replayed ${at(x.last.when)}: ${x.last.status}.` + (x.last.reason ? ' ' + x.last.reason : '') : 'Not replayed yet.'}
            </span>
            {controls && !x.problem && <div><Button disabled={busy} onClick={() => run(x.name)}>Run</Button></div>}
          </Stack>
        </Card>
      ))}
    </Stack>
  )
}

function TicketCard({ project, ticket: t, means, controls, busy, act }: {
  project: string; ticket: Ticket; means: string; controls: boolean; busy: boolean; act: Act
}) {
  const [ask, setAsk] = useState('')
  const l = t.last
  const body = { project, ticket: t.ticket }
  return (
    <Card title={'Ticket ' + t.ticket} style={WRAP} aside={l ? <Badge tone={tone(l.status)} dot>{l.status}</Badge> : undefined}>
      <Stack gap={3}>
        <span style={DIM}>
          {l ? `Last result ${at(l.when)} at commit ${short(l.commit)}: ${l.pass} passed, ${l.fail} failed, ${l.could_not_check} could not be checked.`
            + (l.screens ? ` Screens: ${l.screens.pass} passed, ${l.screens.fail} failed, ${l.screens.could_not_check} could not be checked.` : '')
            : 'No result recorded.'}
        </span>
        {t.from_project && <div><Badge tone="warn">From the project, not run here yet</Badge></div>}
        {t.differs && (
          <Banner tone="warn">
            {'Your tests and the ones in the project differ. '
              + (t.use === 'mine' ? 'Yours count.' : t.use === 'project' ? 'The project’s count.' : 'Say which count before running.')}
          </Banner>
        )}
        {t.differs && controls && (
          <Stack row wrap gap={2}>
            <Button disabled={busy || t.use === 'mine'} onClick={() => act('api/tests/use', { ...body, copy: 'mine' })}>Use mine</Button>
            <Button disabled={busy || t.use === 'project'} onClick={() => act('api/tests/use', { ...body, copy: 'project' })}>Use the project’s</Button>
          </Stack>
        )}
        {t.differs && <h3>{t.use === 'project' ? 'The project’s copy' : 'Your copy'}</h3>}
        {t.criteria && <Saved title="Criterion tests" group={t.criteria} />}
        {t.screens && <Saved title="Screen tests" group={t.screens} note={'For a screen test, ' + means + '.'} />}
        {t.other && (
          <>
            <h3>{t.use === 'project' ? 'Your copy' : 'The project’s copy'}</h3>
            {t.other.criteria && <Saved title="Criterion tests" group={t.other.criteria} />}
            {t.other.screens && <Saved title="Screen tests" group={t.other.screens} />}
          </>
        )}
        {controls && t.mine && <SaveToProject project={project} ticket={t.ticket} busy={busy} act={act} />}
        {t.shot && <Shot project={project} ticket={t.ticket} />}
        {controls && (ask ? (
          <Stack gap={2}>
            <Banner tone="warn">{`Remove the saved tests of ticket ${t.ticket}? They are kept, and can be brought back here.`}</Banner>
            <Stack row wrap gap={2}>
              <Button disabled={busy} onClick={() => { setAsk(''); act('api/tests/remove', { ...body, yes: true }) }}>Remove</Button>
              <Button variant="quiet" onClick={() => setAsk('')}>Cancel</Button>
            </Stack>
          </Stack>
        ) : (
          <Stack row wrap gap={2}>
            <Button disabled={busy} onClick={() => act('api/tests/run', body)}>Run</Button>
            {t.mine && <Button variant="quiet" disabled={busy} onClick={() => setAsk(t.ticket)}>Remove…</Button>}
          </Stack>
        ))}
      </Stack>
    </Card>
  )
}

/** Shows each file that would be written into the project; writes them only on a second press. */
function SaveToProject({ project, ticket, busy, act }: { project: string; ticket: string; busy: boolean; act: Act }) {
  const [shown, setShown] = useState<Saving | null>(null)
  const show = () => act('api/tests/save', { project, ticket }).then(r => setShown(r.files ? r : null))
  const write = () => act('api/tests/save', { project, ticket, yes: true, seen: shown?.seen }).then(r => setShown(r.files ? r : null))
  if (!shown) {
    return <div><Button size="s" disabled={busy} onClick={show}>{ticket === 'all' ? 'Save all to project…' : 'Save to project…'}</Button></div>
  }
  return (
    <Stack gap={2} style={WRAP}>
      <Banner tone={shown.status === 'ask' ? 'warn' : 'ok'}>
        {shown.status === 'ask' ? shown.line : shown.written?.length ? `Written: ${shown.written.join(', ')}. Nothing was committed.` : 'Nothing to write.'}
      </Banner>
      {shown.files?.map(f => (
        <Stack key={f.path} gap={1} style={WRAP}>
          <span><Mono>{f.path}</Mono>{' · ' + (f.state === 'replaces' ? 'differs from what is there' : f.state === 'same' ? 'already the same' : f.state)}</span>
          {f.reason && <span style={DIM}>{f.reason}</span>}
          {f.held_back.length > 0 && <span style={DIM}>{'Held back, as it may hold a secret: ' + f.held_back.join(', ')}</span>}
          {shown.status === 'ask' && (f.diff || f.content) && (
            <details>
              <summary style={{ cursor: 'pointer' }}>{f.diff ? 'What would change' : 'What would be written'}</summary>
              <pre style={{ ...WRAP, whiteSpace: 'pre-wrap' }}>{f.diff ?? f.content}</pre>
            </details>
          )}
        </Stack>
      ))}
      <Stack row wrap gap={2}>
        {shown.status === 'ask' && <Button variant="primary" disabled={busy} onClick={write}>Write the files</Button>}
        <Button variant="quiet" onClick={() => setShown(null)}>Close</Button>
      </Stack>
    </Stack>
  )
}

function Saved({ title, group, note }: { title: string; group: Group; note?: string }) {
  return (
    <Stack gap={2}>
      <h3>{title}</h3>
      <span style={DIM}>{[group.commit && 'Saved at commit ' + short(group.commit), group.saved_at && at(group.saved_at)].filter(Boolean).join(' · ')}</span>
      {note && <span style={DIM}>{note}</span>}
      {group.problem && <Banner tone="bad">{'This file is damaged: ' + group.problem}</Banner>}
      {group.tests.map((x, i) => (
        <details key={i}>
          <summary style={{ cursor: 'pointer' }}>{x.screen ?? `${x.id}: ${x.text}`}</summary>
          <ol style={LIST}>{x.steps.map((s, n) => <li key={n}>{s}</li>)}</ol>
          <span style={DIM}>{x.last_pass ? `Last passed ${at(x.last_pass.when)} at commit ${short(x.last_pass.commit)}.` : 'No pass recorded.'}</span>
        </details>
      ))}
      {!!group.left_out?.length && (
        <details>
          <summary style={{ cursor: 'pointer' }}>{`Left out (${group.left_out.length})`}</summary>
          <ul style={LIST}>{group.left_out.map(c => <li key={c.id}>{`${c.id}: ${c.text}`}<span style={DIM}>{' — ' + c.reason}</span></li>)}</ul>
        </details>
      )}
    </Stack>
  )
}

/** The last screenshot, fetched when asked for. */
function Shot({ project, ticket }: { project: string; ticket: string }) {
  const [open, setOpen] = useState(false)
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!open) return
    let gone = false
    apiImage(`api/tests/shot?project=${encodeURIComponent(project)}&ticket=${encodeURIComponent(ticket)}`)
      .then(u => { if (!gone) setUrl(u) }).catch((e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [open, project, ticket])
  return (
    <Stack gap={2} align="flex-start">
      <Button size="s" variant="quiet" aria-expanded={open} onClick={() => setOpen(o => !o)}>{open ? 'Hide screenshot' : 'Last screenshot'}</Button>
      {open && (error ? <Banner tone="bad">{'Could not load the screenshot: ' + error}</Banner>
        : !url ? <Progress label="Loading screenshot…" />
          : <img src={url} alt={'Last screenshot of ticket ' + ticket} style={{
            width: 'min(100%, calc(var(--ink-space-8) * 6))', height: 'auto',
            border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-m)',
          }} />)}
    </Stack>
  )
}
