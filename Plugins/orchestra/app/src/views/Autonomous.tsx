import { useState } from 'react'
import { Badge, Banner, Button, Card, CollapsibleSection, EmptyState, Grid, PageHeader, Progress, ProjectName, StatCard, Toggle } from '@ink/react'
import { post } from '../api'
import { usePoll, when } from '../lib'
import { errorText } from '../errorText'
import { MARK, useMark } from '../marked'
import s from './Autonomous.module.css'

type Words = { send?: string; command?: string }
type Release = {
  release: string | null; since: string; ticked: boolean; limit_usd: number; total_usd: string | null
  counted_usd: string; at_limit: boolean; problem: string; not_counted: string
}
type Project = {
  key: string; name: string; path: string; on: boolean; trusted: boolean; stops: string[]; limit_usd: number
  release: Release | null; not_held: boolean
  turn_on: (Words & { summary: string; problem: string; stops: string[]; limit_usd: number }) | null
  off: Words | null
}
type Waiting = {
  t: string; key: string; name: string; ticket: string; reason: string; reason_words: string; needs: string
  branch: string; pr: string; session: string; app_session: string
}
type Choice = {
  id: string; t: string; key: string; name: string; ticket: string; chosen: string; others: string[]; why: string
  session: string; unread: boolean; reverse: string[]
}
type Page = {
  remote: boolean
  phone_stop: boolean
  stopped:{ stopped: boolean; since: string; how: string; readable: boolean; resume?: Required<Words> }
  waiting: Waiting[]
  choices: Choice[]
  projects: Project[]
}

const STOPS: { id: string; name: string; asks: string; runs: string }[] = [
  { id: 'spending', name: 'Spending over a limit', asks: 'Stops starting new work at the limit and asks.', runs: 'No limit: it spends what the release needs.' },
  { id: 'irreversible', name: 'Can’t be undone', asks: 'Asks before permanent deletes, force pushes, and overwriting work saved nowhere else.', runs: 'Deletes and force pushes run without asking. They are logged.' },
  { id: 'outward', name: 'Leaves your control', asks: 'Asks before publishing publicly, sending to the App Store or TestFlight, and posting or messaging as you.', runs: 'It can publish, post and message as you without asking.' },
  { id: 'merging', name: 'Merging and releasing', asks: 'Asks before every merge and release.', runs: 'Merges once the Merging gate’s checks pass and no Critical finding is open. Releases without asking.' },
]

const dollars = (v: string) => `$${Number(v).toFixed(2)}`

/** What the release has cost against its limit, in words. */
function spent(r: Release): string {
  const release = r.release ?? 'this release'
  if (r.problem) return `The cost of ${release} cannot be read, which counts as at the limit.`
  if (r.total_usd === null) return `At least ${dollars(r.counted_usd)} on ${release}; some sessions cannot be read, which counts as at the limit of $${r.limit_usd}.`
  return `${dollars(r.total_usd)} of $${r.limit_usd} spent on ${release}`
}

/** Words the user sends to a session, or a command they run in their terminal. */
function Send({ words }: { words: Words }) {
  return (
    <>
      {words.send && <><p className={s.dim}>Send this to a session in the project:</p><code className={s.words}>{words.send}</code></>}
      {words.command && <><p className={s.dim}>Or run this in your terminal:</p><code className={s.words}>{words.command}</code></>}
    </>
  )
}

function StopBar({ page, busy, onStop }: { page: Page; busy: boolean; onStop: () => void }) {
  const [resume, setResume] = useState(false)
  const { stopped, projects, remote } = page
  const on = projects.filter(p => p.on)
  if (stopped.stopped) {
    return (
      <Banner tone="bad" title="Stopped."
        action={!remote && stopped.resume ? <Button onClick={() => setResume(v => !v)}>Resume</Button> : undefined}>
        <div className={s.item}>
          <p>No agent takes a new step in any autonomous project. A command already running finishes.{when(stopped.since) ? ` Since ${when(stopped.since)}.` : ''}</p>
          {!stopped.readable && <p>The record cannot be read, which counts as stopped.</p>}
          {remote && <p>Resume on your Mac.</p>}
          {resume && stopped.resume && <><p>Only you resume. This page does not.</p><Send words={stopped.resume} /></>}
        </div>
      </Banner>
    )
  }
  const first = on[0]
  if (!projects.length) return null // nothing to stop
  return (
    <Card>
      <div className={s.item}>
      <div className={s.bar}>
        <span>
          {!first ? 'No project runs on its own.'
            : on.length > 1 ? `${on.length} projects are running on their own.`
              : first.release?.release ? `${first.name} is working on release ${first.release.release}.` : `${first.name} runs on its own.`}
        </span>
        {(!remote || page.phone_stop) && <Button variant="danger" busy={busy} disabled={busy} onClick={onStop}>Stop everything</Button>}
      </div>
      {remote && page.phone_stop && <p className={s.dim}>No agent in an autonomous project takes a new step. A command already running finishes. Resume is on your Mac.</p>}
      </div>
    </Card>
  )
}

function WaitingRows({ rows }: { rows: Waiting[] }) {
  if (!rows.length) return <EmptyState title="Nothing is waiting for you." />
  return (
    <div className={s.list}>
      {rows.map(w => (
        <Card key={`${w.key}:${w.ticket}:${w.t}`}>
          <div className={s.item}>
            <div className={s.row}>
              <strong><ProjectName name={w.name} mark={MARK} /></strong>
              <span>ticket {w.ticket}</span>
              <Badge tone="warn">{w.reason_words}</Badge>
            </div>
            <p>{w.needs}</p>
            <p className={s.dim}>
              {[w.branch && `branch ${w.branch}`, w.pr && `PR ${w.pr}`, when(w.t), w.session && `session ${w.session.slice(0, 8)}`].filter(Boolean).join(' · ')}
            </p>
            <p className={s.dim}>Answer in that session. This page cannot record a yes.</p>
          </div>
        </Card>
      ))}
    </div>
  )
}

function ChoiceRows({ rows, remote, busy, onRead }: { rows: Choice[]; remote: boolean; busy: boolean; onRead: (c: Choice) => void }) {
  const [reversing, setReversing] = useState('')
  const mark = useMark()
  if (!rows.length) return <EmptyState title="No choices yet." />
  return (
    <div className={s.list}>
      {rows.map(c => (
        <Card key={c.id}>
          <div className={s.item}>
            <div className={s.row}>
              <strong>{c.chosen}</strong>
              {c.unread && <Badge tone="info">not read</Badge>}
            </div>
            <div className={s.row}>
              <span><ProjectName name={c.name} mark={mark(c.name, { key: c.key })} /></span>
              <span className={s.dim}>ticket {c.ticket} · {when(c.t)}</span>
            </div>
            <dl className={s.facts}>
              <dt>Other options</dt><dd>{c.others.join('; ')}</dd>
              <dt>Why</dt><dd>{c.why}</dd>
            </dl>
            <div className={s.row}>
              <Button size="s" aria-expanded={reversing === c.id} onClick={() => setReversing(v => (v === c.id ? '' : c.id))}>Reverse</Button>
              {c.unread && !remote && <Button size="s" variant="quiet" disabled={busy} onClick={() => onRead(c)}>Mark read</Button>}
            </div>
            {reversing === c.id && (
              <>
                <p className={s.dim}>Paste into the session:</p>
                {c.reverse.map(words => <code key={words} className={s.words}>{words}</code>)}
                <p className={s.dim}>This is new work, not an undo (a new pull request if the first one was merged).</p>
              </>
            )}
          </div>
        </Card>
      ))}
    </div>
  )
}

/** One project: its switch, its stops and its spending limit. The switch shows the state; it changes nothing. */
function ProjectCard({ project: p, remote }: { project: Project; remote: boolean }) {
  const [open, setOpen] = useState(false)
  const ticked = p.on ? p.stops : p.turn_on?.stops ?? []
  const limit = p.on ? p.limit_usd : p.turn_on?.limit_usd ?? p.limit_usd
  return (
    <Card>
      <div className={s.item}>
        <div className={s.bar}>
          <strong><ProjectName name={p.name} mark={p.on ? MARK : null} /></strong>
          {remote
            ? <Badge tone={p.on ? 'accent' : 'neutral'}>{p.on ? 'On' : 'Off'}</Badge>
            : <Toggle checked={p.on} onChange={() => setOpen(v => !v)} label={p.on ? 'On' : 'Off'} />}
        </div>
        {!p.trusted && <Banner tone="warn">The record of your yeses cannot be trusted for this project, so every stop is held.</Banner>}
        {p.not_held && <Banner tone="warn">Stop everything does not hold this project: its Claude settings switch the Orchestra plugin or its hooks off.</Banner>}
        {p.release && <><p>{spent(p.release)}</p><p className={s.dim}>{p.release.not_counted}</p></>}
        {open && !remote && !p.on && p.turn_on && (
          <div className={s.item}>
            <strong>Turn on Autonomous Mode for {p.name}?</strong>
            {p.turn_on.problem
              ? <Banner tone="bad">The settings of this project cannot be read: {p.turn_on.problem}</Banner>
              : <p className={s.summary}>{p.turn_on.summary}</p>}
            <p className={s.dim}>It runs to the end of the release you start, then reports and stops. Only you can turn this on or change it. This page records no yes.</p>
            <Send words={p.turn_on} />
            <p className={s.dim}>Your Mac then asks for Touch ID or your password, and the mode stays off while it waits.</p>
            <div className={s.row}><Button size="s" variant="quiet" onClick={() => setOpen(false)}>Close</Button></div>
          </div>
        )}
        {open && !remote && p.on && p.off && (
          <div className={s.item}>
            <strong>Turn off Autonomous Mode for {p.name}</strong>
            <p className={s.dim}>Your saved gates decide again. This page records no yes.</p>
            <Send words={p.off} />
            <div className={s.row}><Button size="s" variant="quiet" onClick={() => setOpen(false)}>Close</Button></div>
          </div>
        )}
        <div className={s.fold}>
        <CollapsibleSection title={`Stops for ${p.name} (${ticked.length} ticked)`} defaultOpen={false} storageKey={`orchestra-autonomous:${p.key}`}>
          <div className={s.item}>
            {!ticked.length && (
              <Banner tone="warn">No stops. Nothing above waits for you. Gates you set to Block on the Gates page still block, and other gates still ask.</Banner>
            )}
            <div className={s.stops}>
              {STOPS.map(stop => (
                <div key={stop.id} className={s.stop}>
                  <strong>{stop.name}</strong>
                  <Badge tone={ticked.includes(stop.id) ? 'accent' : 'neutral'}>{ticked.includes(stop.id) ? 'ticked' : 'not ticked'}</Badge>
                  <p className={s.dim}>{ticked.includes(stop.id) ? stop.asks : stop.runs}</p>
                  {stop.id === 'spending' && ticked.includes(stop.id) && <p>Limit ${limit} a release</p>}
                </div>
              ))}
            </div>
            <p className={s.dim}>{p.on ? 'To change a stop or the limit, ask a session in this project. To untick a stop or raise the limit, your Mac also asks for Touch ID or your password.' : 'These are the stops it would start with. You can change them after.'}</p>
          </div>
        </CollapsibleSection>
        </div>
      </div>
    </Card>
  )
}

export function AutonomousPage() {
  const state = usePoll<Page>('api/autonomous', 30000)
  // what a write answered, shown until the next read
  const [answer, setAnswer] = useState<{ for: Page | null; page: Page } | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const page = answer && answer.for === state.data ? answer.page : state.data

  function write(path: string, body: unknown, failed: string) {
    setBusy(true)
    setProblem(null)
    post<Page>(path, body).then(
      next => { setAnswer({ for: state.data, page: next }); state.reload() },
      (e: Error) => { setProblem(`${failed}: ${e.message}.`); state.reload() },
    ).finally(() => setBusy(false))
  }

  const stop = () => write('api/autonomous/stop', {},
    page?.remote ? 'The stop was not confirmed. Check on your Mac' : 'Not stopped. Stop the sessions in the app')
  const read = (c: Choice) => write('api/autonomous/read', { key: c.key, choice: c.id }, 'Not marked read')
  const on = page?.projects.filter(p => p.on) ?? []
  const unread = page?.choices.filter(c => c.unread).length ?? 0

  return (
    <>
      <PageHeader title="Autonomous" subtitle="Projects whose agents work on their own and stop only where you said." />
      <div className={s.screen}>
        {page?.remote && <Banner tone="info">{page.phone_stop
          ? 'A phone can look and stop everything. Turn modes on or off, and resume, on your Mac.'
          : 'Look only on a phone. Turn modes on or off, and stop everything, on your Mac.'}</Banner>}
        {state.error && (
          <Banner tone="bad" action={<Button onClick={state.reload}>Try again</Button>}>
            Could not read which projects are autonomous. Do not assume it is off: check in your session. {errorText(state.error)}
          </Banner>
        )}
        {problem && <Banner tone="bad">{problem}</Banner>}
        {!page && !state.error && <Progress label="Loading…" />}
        {page && (
          <>
            <StopBar page={page} busy={busy} onStop={stop} />
            <Grid min="150px">
              <StatCard label="Waiting for you" value={String(page.waiting.length)} />
              <StatCard label="Choices you have not read" value={String(unread)} />
              {on.map(p => p.release && (
                <StatCard key={p.key} label={<span><ProjectName name={p.name} mark={MARK} /></span>}
                  value={p.release.total_usd === null ? 'unknown' : dollars(p.release.total_usd)}
                  note={<>
                    {spent(p.release)}
                    {p.release.total_usd !== null && <meter style={{ display: 'block', width: '100%' }} min={0} max={p.release.limit_usd} value={Number(p.release.total_usd)} aria-label={spent(p.release)} />}
                  </>} />
              ))}
            </Grid>
            {!on.length && page.projects.length > 0 && (
              <EmptyState title="No project runs on its own.">Pick a project to turn it on. You see what will run and what still asks before anything changes.</EmptyState>
            )}
            <section>
              <h2>Waiting for you</h2>
              <WaitingRows rows={page.waiting} />
            </section>
            <section>
              <h2>Choices agents made</h2>
              <ChoiceRows rows={page.choices} remote={page.remote} busy={busy} onRead={read} />
              <p className={s.dim}>The list is what agents wrote down. Orchestra cannot check that every choice made it in.</p>
            </section>
            <section>
              <h2>Projects</h2>
              {!page.projects.length && <EmptyState title="No projects recorded yet." />}
              <div className={s.list}>
                {page.projects.map(p => <ProjectCard key={p.key} project={p} remote={page.remote} />)}
              </div>
            </section>
          </>
        )}
      </div>
    </>
  )
}
