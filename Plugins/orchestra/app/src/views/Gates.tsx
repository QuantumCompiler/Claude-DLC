import { useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { ActionBar, Badge, Banner, Button, Card, CollapsibleSection, Mono, PageHeader, Progress, ProjectName, Segmented, TextField, Toggle } from '@ink/react'
import type { SegmentedOption } from '@ink/react'
import { get, post } from '../api'
import { money, Project, usePoll, when } from '../lib'
import { Autonomous, MARK } from '../marked'
import s from './Gates.module.css'

type Row = {
  key: string
  kind: 'bool' | 'int' | 'list' | 'str'
  value: unknown
  default: unknown
  source: string
  user: unknown
  project: unknown
  pending?: boolean
  pending_value?: string
  readonly: boolean
  comment?: string
  choices?: string[]
}
type Described = {
  scopes: { user: string; project: string | null }
  environment: string | null
  settings: Row[]
  remote: boolean
}
type Entry = { t: string; gate: string; action: string; tool: string; subject: string; reason: string; session: string }
type Scope = 'user' | 'project'
type Yes = { n: number; call: string; scope: string; session: string; how: string; t: string; open: boolean; used: { t: string; session: string }[]; withdrawn: string }
type Yeses = { approvals: Yes[]; events: { t: string; text: string }[] }
type Status = { text: string; kind: 'ok' | 'bad' } | null

/** A setting of a gate as the page shows it: what is in force, or the edit not saved yet. */
type Read = (key: string) => string

type Gate = {
  id: string
  name: string
  /** The name the settings and the records use, shown faint beside a different shown name. */
  also?: string
  built: boolean
  decides: string
  /** One line for off, warn, ask and enforce: what the gate's code does in that mode. */
  now: (read: Read) => [string, string, string, string]
  /** For a gate that can stop a call: what runs while it is off or only warns. */
  opens?: string
}

const NOT_CHECKED = 'Off: not checked.'

const GATES: Gate[] = [
  {
    id: 'destructive', name: 'Destructive', built: true, decides: 'Resets, deletes, force pushes and migrations.',
    now: read => {
      const skips = read('gates.destructive.allow_in_worktree') === 'on' ? ' Allowed in a git worktree.' : ''
      return [NOT_CHECKED, 'Warn: runs, and is logged.' + skips, 'Stops and asks you first.' + skips, 'Blocked, without asking.' + skips]
    },
    opens: 'Without Ask or Block, the commands this gate lists (by default resets, recursive deletes, force pushes and migrations) run with no stop from Orchestra.',
  },
  {
    id: 'config', name: 'Config', built: true, decides: 'Edits to CLAUDE.md, settings and memory.',
    now: () => [NOT_CHECKED, 'Warn: allowed, and logged.', 'Stops and asks you first.', 'Blocked, without asking.'],
    opens: 'Without Ask or Block, a session can change the guarded files (by default CLAUDE.md, Claude Code settings and memory) with no stop from Orchestra.',
  },
  {
    id: 'scope', name: 'Scope', built: true, decides: 'An implementation run growing past its files or a size limit.',
    now: read => {
      const stops = read('gates.scope.at_limit') === 'ask' ? 'Stops the run and asks.' : 'Stops the run.'
      return [NOT_CHECKED, "Warn: noted in the run's report.", stops, stops]
    },
  },
  {
    id: 'outward', name: 'Outward', built: true, decides: 'Publishing, posting, messages and pushes elsewhere.',
    now: () => [NOT_CHECKED, 'Warn: goes ahead, and is logged unless a choice below says Allow.', 'Asks or refuses, as each choice below says.', 'Blocks, except where a choice below says Allow.'],
    opens: 'Without Ask or Block, publishing, posting, messages, pushes elsewhere and edits in other repositories go ahead with no stop from Orchestra.',
  },
  {
    id: 'mr', name: 'Merge', also: 'MR', built: true, decides: 'Who may merge, and what must be true first.',
    now: () => [NOT_CHECKED, 'Warn: merges, and is logged.', 'Stops and asks, unless your settings let the session merge and the checks pass.', 'Blocked, unless your settings let the session merge and the checks pass.'],
    opens: 'Without Ask or Block, merges and pushes to a default branch go ahead with no stop from Orchestra, whether or not CI and the review passed.',
  },
  {
    id: 'pr', name: 'Open pull requests', built: true, decides: 'Whether a session may open a pull or merge request.',
    now: () => ['Off: opens freely.', '', 'Asks you first.', ''],
  },
  {
    id: 'budget', name: 'Budget', built: true, decides: 'Spend per run and per release.',
    now: read => {
      const at = read('gates.budget.warn_at').split(',').map(p => p.trim()).filter(Boolean).map(p => `${p}%`).join(', ')
      const applies = read('gates.budget.at_cap') === 'ask'
        ? 'Applies your cap; when it is spent, the run ends and asks you.'
        : 'Applies your cap; when it is spent, the run ends.'
      return ['Off: no notices.', `Warn: a notice at ${at} and when spent.`, applies, applies]
    },
  },
  {
    id: 'plan_limit', name: 'Plan limit', built: true, decides: 'The 5-hour and weekly percent of your plan.',
    now: () => ['Off: not watched.', 'Warn: a notice; nothing stops.', 'Stops stage agents at the limit and asks. A run ends before its next stage.', 'Stops every agent at the limit and asks. A run ends before its next stage.'],
  },
  {
    id: 'escalation', name: 'Escalation', built: true, decides: "When a run may step up to the session's model.",
    now: () => ['Off: the gate adds nothing.', 'Warn: a notice when a run steps up.', 'Applies the rules below.', 'Applies the rules below.'],
  },
  {
    id: 'fix_round', name: 'Fix rounds', built: true, decides: 'How many tries to fix a draft.',
    now: () => ["Off: only the playbook's limit.", 'Warn: a notice at the last round and when the rounds are used up.', 'Applies the limit below.', 'Applies the limit below.'],
  },
  {
    id: 'resource', name: 'Heavy work', also: 'Resource', built: true, decides: 'Builds and tests at once, across every session.',
    now: read => {
      const at = read('gates.resource.at_cap')
      const refuses = 'Stops at once when no slot is free.'
      const stops = 'Waits for a free slot, else stops.'
      return [
        'Off: no limit.',
        'Warn: runs, and is recorded when no slot was free.',
        at === 'refuse' ? refuses : at === 'wait' ? stops : 'Waits for a free slot, then asks you.',
        at === 'refuse' ? refuses : stops,
      ]
    },
    opens: 'Without Ask or Block, any number of heavy jobs (builds, tests, simulators, containers, installs) can start at once, however busy this machine is, and it may slow to a crawl.',
  },
  {
    id: 'automation', name: 'Automation', built: true, decides: 'When an automated agent may run.',
    now: () => ['Off: any time.', 'Warn: runs outside your times are logged.', 'Asks outside your times.', 'Only runs inside your times.'],
  },
  {
    id: 'concurrency', name: 'Concurrency', built: true, decides: 'Sessions at once, two editing one file, cleanup.',
    now: () => ['Off: not watched.', 'Warn: noted, nothing stops.', 'Stops and asks you.', 'Blocked.'],
  },
  {
    id: 'question', name: 'Questions', also: 'Question', built: true, decides: "Where a session's questions go.",
    now: () => [NOT_CHECKED, 'Warn: never stops a tool. Ask and Block do the same.', 'The same as Warn: never stops a tool.', 'The same as Warn: never stops a tool.'],
  },
]

/** The gates shown up front, in this order; every other one is under "More gates". */
const FRONT = ['budget', 'pr', 'mr']

const GROUPS: { title: string; gates: string[] }[] = [
  { title: 'Your work', gates: ['destructive', 'config', 'scope'] },
  { title: 'Leaving your machine', gates: ['outward'] },
  { title: 'Cost and limits', gates: ['plan_limit', 'escalation', 'fix_round'] },
  { title: 'This machine, sessions and questions', gates: ['resource', 'automation', 'concurrency', 'question'] },
]

// Each gate's settings in the page's order, by the last part of the key. `rare` sit under "Rarely used". A setting
// that is in neither list is still shown, after the common ones.
const SETTINGS: Record<string, { common: string[]; rare: string[] }> = {
  destructive: { common: ['allow_in_worktree', 'notify'], rare: ['patterns', 'script_patterns'] },
  config: { common: ['require_backup', 'notify'], rare: ['paths'] },
  scope: { common: ['max_extra_files', 'max_changed_lines', 'at_limit'], rare: [] },
  outward: { common: ['publish', 'post', 'message', 'other_repos', 'notify'], rare: ['allow_repos'] },
  mr: { common: ['who', 'require_ci_green', 'block_on_critical', 'require_review'], rare: ['device_checks_required', 'default_branches'] },
  budget: { common: ['release_cap_usd', 'cap_usd','at_cap', 'warn_at'], rare: [] },
  plan_limit: { common: ['five_hour_warn', 'five_hour_stop', 'weekly_warn', 'weekly_stop', 'at_stop'], rare: ['stale_minutes'] },
  escalation: { common: ['allow_step_up', 'ask_above'], rare: ['max_step_ups'] },
  fix_round: { common: ['max_rounds', 'at_limit'], rare: [] },
  resource: { common: ['at_cap', 'wait_seconds'], rare: ['min_free_ram_pct', 'max_load_x100', 'min_free_disk_gb', 'classes', 'machine_dir'] },
  automation: { common: ['windows', 'quiet_hours', 'weekdays_only'], rare: ['applies_to'] },
  concurrency: { common: ['max_sessions', 'max_writers_per_file', 'cleanup'], rare: ['active_minutes'] },
  question: { common: ['route', 'notify'], rare: ['digest_minutes', 'interrupt_on'] },
}

const MODE_LABELS: Record<string, string> = { off: 'Off', warn: 'Warn', ask: 'Ask', enforce: 'Block' }
const MODE_TONES: Record<string, SegmentedOption['tone']> = { warn: 'warn', ask: 'accent', enforce: 'bad' }

/** Your own list of accepted project values: a project file that sets it is never accepted. */
const ACCEPTED_LIST = 'gates.accepted_project_overrides'
const ACCEPTED_LIST_TEXT = 'A project file cannot set this. Only your own settings file holds the list of what you accepted.'

/** What a waiting setting outside the gates does, said under its name. */
const MEANINGS: Record<string, string> = {
  enabled: 'Off turns every Orchestra part off in this project: no hook acts and no helper agent is offered.',
  'nest.workflows': 'On lets a Lead draft a large job that splits well with one Workflow of up to 10 agents.',
  'nest.drafter_permission_mode': "The permission mode a Drafter is started in. With Bypass permissions it is not asked before any action; Orchestra's Drafter gate still limits its tools, and its edits to its file area.",
  'playbook.max_usd': 'Whole dollars one run may spend on its stages: no new stage starts once they are spent. 0 means no limit, and so does not limit a run at all.',
  'playbook.confirm_step_up': "On: a run pauses and asks before it steps up to the session's model. Off: it steps up by itself.",
  'personas.owns_mode': "What a persona's routine does about a changed file outside the persona's area and the files you named: Off does not check, Warn lists it, Enforce fails the run. A run that requires Enforce keeps it.",
}

const LABELS: Record<string, string> = {
  enabled: 'Orchestra',
  'nest.workflows': 'Drafting with a Workflow',
  'nest.drafter_permission_mode': "Drafters' permission mode",
  'playbook.max_usd': 'Spend limit per run (dollars)',
  'playbook.confirm_step_up': 'Ask before the step-up',
  'personas.owns_mode': "Files outside a persona's area",
  'conduct.merge_without_asking': 'Merge without asking',
  'conduct.start_next_without_asking': 'Start the next unit without asking',
  'gates.question.route': 'Questions go to', 'gates.question.digest_minutes': 'Batch questions for (minutes)',
  'gates.question.interrupt_on': 'A hard stop interrupts at once', 'gates.question.notify': 'Who is told',
  'gates.destructive.patterns': 'Commands that count (patterns)', 'gates.destructive.allow_in_worktree': 'Allow in a worktree',
  'gates.destructive.script_patterns': 'Script calls that count (patterns, scripts only)',
  'gates.destructive.notify': 'Who is told',
  'gates.config.paths': 'Guarded files', 'gates.config.require_backup': 'Require a backup first', 'gates.config.notify': 'Who is told',
  'gates.outward.publish': 'Publishing', 'gates.outward.post': 'Posting', 'gates.outward.message': 'Sending messages',
  'gates.outward.other_repos': 'Pushing to other repositories', 'gates.outward.allow_repos': 'Repositories a push may go to',
  'gates.outward.notify': 'Who is told',
  'gates.resource.wait_seconds': 'Wait for a free slot (s)', 'gates.resource.at_cap': 'When no slot opens',
  'gates.resource.cap.xcodebuild': 'Most xcodebuild jobs (0 = automatic)', 'gates.resource.cap.simulator': 'Most simulator jobs (0 = automatic)',
  'gates.resource.cap.docker': 'Most docker jobs (0 = automatic)', 'gates.resource.cap.node': 'Most node jobs (0 = automatic)',
  'gates.resource.cap.tests': 'Most test runs (0 = automatic)', 'gates.resource.cap.compile': 'Most compile jobs (0 = automatic)',
  'gates.resource.min_free_ram_pct': 'Wait below this free memory (%)', 'gates.resource.max_load_x100': 'Wait above this load per core (x100)',
  'gates.resource.min_free_disk_gb': 'Wait below this free disk (GB)', 'gates.resource.classes': 'Heavy commands (class:pattern)',
  'gates.resource.machine_dir': 'Shared folder',
  'gates.mr.who': 'Who may merge', 'gates.mr.require_ci_green': 'Require CI to be green',
  'gates.mr.block_on_critical': 'Block on open Critical findings', 'gates.mr.require_review': 'Require a Foundry review',
  'gates.mr.device_checks_required': 'Device checks you must have done', 'gates.mr.default_branches': 'Branches that count as default',
  'gates.automation.windows': 'Allowed windows (e.g. Mon-Fri 08:00-22:00)', 'gates.automation.quiet_hours': 'Quiet hours (e.g. 22:00-07:00)',
  'gates.automation.weekdays_only': 'Weekdays only', 'gates.automation.applies_to': 'Applies to (engine, agent)',
  'gates.concurrency.max_sessions': 'Most sessions at once (0 = no limit)', 'gates.concurrency.max_writers_per_file': 'Most sessions editing one file (0 = no check)',
  'gates.concurrency.active_minutes': 'A session counts as active for (minutes)', 'gates.concurrency.cleanup': 'Finished worktrees',
  'gates.scope.max_extra_files': 'Most files outside the declared area', 'gates.scope.max_changed_lines': 'Most changed lines (0 = no limit)',
  'gates.scope.at_limit': 'At the limit',
  'gates.plan_limit.five_hour_warn': 'Warn at this 5-hour percent', 'gates.plan_limit.five_hour_stop': 'Stop at this 5-hour percent',
  'gates.plan_limit.weekly_warn': 'Warn at this weekly percent', 'gates.plan_limit.weekly_stop': 'Stop at this weekly percent',
  'gates.plan_limit.at_stop': 'At the stop percent', 'gates.plan_limit.stale_minutes': 'Ignore a reading older than (minutes)',
  'gates.budget.warn_at': 'Warn at these percents of the budget (e.g. 70, 90)', 'gates.budget.cap_usd': 'Budget when a run has none (dollars, 0 = none)',
  'gates.budget.at_cap': 'When the budget is spent', 'gates.budget.release_cap_usd': 'Budget per release (dollars, 0 = none)',
  'gates.escalation.allow_step_up': 'Allow the step-up to the session\'s model', 'gates.escalation.max_step_ups': 'Most step-ups (0 or 1)',
  'gates.escalation.ask_above': 'Ask first before',
  'gates.fix_round.max_rounds': 'Most fix rounds (0 = the playbook limit)', 'gates.fix_round.at_limit': 'When the rounds are used up',
}

const CHOICE_LABELS: Record<string, string> = {
  conductor: 'Conductor', session: 'The session', digest: 'Digest', none: 'No one',
  allow: 'Allow', ask: 'Ask', deny: 'Deny', refuse: 'Refuse', wait: 'Wait',
  user: 'Only me', session_after_checks: 'The session, once CI is green', stop: 'Stop the run', finish_stage: 'Finish the stage, then stop', off: 'Off', report: 'Report them',
  never: 'Never', step_up: 'Step up to the stronger model',
  on: 'On', warn: 'Warn', enforce: 'Enforce', acceptEdits: 'Accept edits', default: 'Default', bypassPermissions: 'Bypass permissions',
}

const ACTION_TONES: Record<string, 'neutral' | 'warn' | 'accent' | 'bad'> = { allow: 'neutral', warn: 'warn', ask: 'accent', deny: 'bad' }

function gateOf(key: string): Gate | undefined {
  const id = key.startsWith('gates.') ? key.split('.')[1] : ''
  return GATES.find(g => g.id === id)
}

// A setting's plain name: the table above, else "<Gate> gate: mode" for a mode key, else the key itself.
function labelOf(key: string): string {
  if (LABELS[key]) return LABELS[key]
  const g = gateOf(key)
  return g && key.endsWith('.mode') ? `${g.name} gate: mode` : key
}

/** Whether a setting has a written name: one in the table above, or a gate's mode. */
function named(key: string): boolean {
  return key in LABELS || (!!gateOf(key) && key.endsWith('.mode'))
}

/** How a project's ask names its setting: the gate, and the setting when it is not the mode; else the key. */
function askName(key: string): string {
  if (!named(key)) return key
  const g = gateOf(key)
  if (!g) return labelOf(key)
  if (key.endsWith('.mode')) return g.name
  const label = LABELS[key]
  return `${g.name}, ${label.charAt(0).toLowerCase()}${label.slice(1)}`
}

// A value in words: a mode or a choice as its label, an empty list as "none", anything else as it is.
function valueText(row: Row, text: string): string {
  if (row.key.endsWith('.mode')) return MODE_LABELS[text] ?? text
  if (row.choices) return CHOICE_LABELS[text] ?? text
  return text === '' ? 'none' : text
}

/** A setting's help for this page: without the "Gate X:" lead, and with the mode called what the page calls it. */
function plainHelp(comment: string): string {
  const text = comment.replace(/^Gate [\w-]+: /, '').replace(/off, warn, ask or enforce/, 'Off, Warn, Ask or Block').replace(/\benforce\b/g, 'Block')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** The first sentence: the line shown; the rest is behind "More". */
function firstSentence(text: string): string {
  return /^.*?\.(?=\s|$)/.exec(text)?.[0] ?? text
}

function asText(kind: Row['kind'], v: unknown): string {
  if (kind === 'bool') return v === true ? 'on' : 'off'
  if (kind === 'list') return Array.isArray(v) ? v.join(', ') : String(v)
  return String(v)
}

function sourceText(row: Row): string {
  const from = row.source
  if (row.pending) return 'waiting for your yes'
  if (from.startsWith('user')) return 'set for all projects'
  if (from.startsWith('project')) return 'set for this project'
  if (from.startsWith('environment')) return 'set by ' + from.slice(from.indexOf('(') + 1, -1)
  return 'default'
}

function plural(n: number): string {
  return `${n} change${n === 1 ? '' : 's'}`
}

/** A decision's time in the reader's own zone, short. */
function shortTime(t: string): string {
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** A subject cut to fit a row; the full text stays in the title. */
function cut(text: string, n: number): string {
  return text.length > n ? text.slice(0, n) + '…' : text
}

type Covered = { gate: string; stop: string; ticked: boolean; saved: string; now: string; note: string }
type Mode = { on: boolean; name?: string; gates?: Covered[] }

/** For a project in Autonomous Mode: which stop covers which gate, and what each gate does now. */
function AutonomousGates() {
  const picked = useContext(Project)
  const mode = usePoll<Mode>(picked ? `api/autonomous/gates?project=${encodeURIComponent(picked)}` : 'api/autonomous/gates', 30000)
  if (mode.error && !mode.data) {
    return <Banner tone="bad">Could not read whether this project is autonomous. Do not assume it is off: check in your session.</Banner>
  }
  if (!mode.data?.on) return null
  const name = mode.data.name ?? 'This project'
  return (
    <Card className={s.record}>
      <strong><ProjectName name={name} mark={MARK} /></strong>
      <p className={s.dim}>{name} is autonomous. Its stops decide the marked gates for this project. Your saved values are kept and come back when you turn it off.</p>
      {(mode.data.gates ?? []).map(row => (
        <div key={row.gate} className={s.log}>
          <strong>{GATES.find(g => g.id === row.gate)?.name ?? row.gate}</strong>
          {row.stop && <Badge tone="accent">stop</Badge>}
          <Badge tone={row.now === 'enforce' ? 'bad' : row.now === 'ask' ? 'accent' : row.now === 'warn' ? 'warn' : 'neutral'}>
            {MODE_LABELS[row.now] ?? row.now}
            {!row.stop ? ', as saved' : row.ticked && row.now === 'ask' ? ', held by a stop' : ''}
          </Badge>
          <span className={s.dim}>{row.note} Saved: {MODE_LABELS[row.saved] ?? row.saved}.</span>
        </div>
      ))}
    </Card>
  )
}

type Release = {
  release?: string | null
  since?: string
  total_usd?: string | null
  counted_usd?: string
  problem?: string
  unread?: number
  not_counted?: string
}

/** What the current release has cost, against the budget per release chosen (saved or not). */
function ReleaseCost({ chosen }: { chosen: number }) {
  const cost = usePoll<Release>('api/gates/release', 60000)
  const d = cost.data
  if (!d) {
    return (
      <div className={s.release}>
        {cost.error ? <Banner tone="bad">Could not read the release's cost: {cost.error}</Banner> : <Progress label="Reading this release's cost…" />}
      </div>
    )
  }
  if (d.since === undefined) return null // no project here
  const name = d.release ? `Release ${d.release}` : 'This release'
  if (d.problem || d.unread) {
    const why = d.problem || `${d.unread} session${d.unread === 1 ? '' : 's'} could not be read; ${money(d.counted_usd)} could be counted`
    return (
      <div className={s.release}>
        <Banner tone="bad">{name}: the cost cannot be read ({why}). A budget counts that as reached.</Banner>
      </div>
    )
  }
  if (!d.since) {
    return <p className={`${s.release} ${s.dim}`}>No release start on record: a budget per release counts from when you set it.</p>
  }
  return (
    <div className={`${s.release} ${s.row}`}>
      <span>{name} has cost <strong>{money(d.total_usd)}</strong> since {when(d.since)}.</span>
      {chosen > 0 && Number(d.total_usd) >= chosen && <Badge tone="warn">would be reached already</Badge>}
      <span className={s.dim}>{d.not_counted}</span>
    </div>
  )
}

export function Gates() {
  const thisProject = useContext(Autonomous).here ? 'This project · Autonomous' : 'This project'
  const [described, setDescribed] = useState<Described | null>(null)
  const [scope, setScope] = useState<Scope>('user')
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [resets, setResets] = useState<string[]>([])
  const [status, setStatus] = useState<Status>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [epoch, setEpoch] = useState(0)
  const [fresh, setFresh] = useState<Record<string, number>>({})
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [logError, setLogError] = useState<string | null>(null)
  const [yeses, setYeses] = useState<Yeses | null>(null)
  const [yesError, setYesError] = useState<string | null>(null)
  const [planFresh, setPlanFresh] = useState<boolean | null>(null)
  const [accepting, setAccepting] = useState(false)
  const [accepted, setAccepted] = useState<{ text: string; kind: 'ok' | 'bad'; undo?: string[] } | null>(null)
  const [names, setNames] = useState(false)

  useEffect(() => {
    let live = true
    get<Described>('api/settings').then(
      d => { if (live) setDescribed(d) },
      (e: Error) => { if (live) setLoadError('Could not read the settings: ' + e.message) },
    )
    return () => { live = false }
  }, [])

  const remote = !!described?.remote
  const loaded = described !== null
  useEffect(() => {
    if (!loaded || remote) return
    let live = true
    get<{ entries: Entry[] }>('api/gates/log?limit=50').then(
      d => { if (live) setEntries(d.entries) },
      (e: Error) => { if (live) setLogError('Could not read the decisions: ' + e.message) },
    )
    return () => { live = false }
  }, [loaded, remote])

  useEffect(() => {
    if (!loaded || remote) return
    let live = true
    get<Yeses>('api/approvals').then(
      d => { if (live) setYeses(d) },
      (e: Error) => { if (live) setYesError('Could not read your yeses: ' + e.message) },
    )
    return () => { live = false }
  }, [loaded, remote])

  function withdraw(n: number) {
    post<Yeses>('api/approvals/withdraw', { n }).then(
      d => { setYeses(d); setYesError(null) },
      (e: Error) => setYesError('Not withdrawn: ' + e.message),
    )
  }

  useEffect(() => {
    if (!loaded) return
    let live = true
    get<{ available: boolean; fresh?: boolean }>('api/plan-limits').then(
      d => { if (live) setPlanFresh(!!d.available && d.fresh === true) },
      () => { if (live) setPlanFresh(false) },
    )
    return () => { live = false }
  }, [loaded])

  const count = Object.keys(edits).length + resets.length
  const shown = (row: Row) => (row.key in edits ? edits[row.key] : asText(row.kind, row.value))
  const rows = (described?.settings ?? []).filter(r => r.key.startsWith('gates.'))
  const byKey = new Map(rows.map(r => [r.key, r]))
  const read: Read = key => {
    const row = byKey.get(key)
    return row ? shown(row) : ''
  }

  /** Records an edit; back to the value in force is no edit. */
  function setEdit(row: Row, text: string) {
    setEdits(prev => {
      const next = { ...prev }
      if (text === asText(row.kind, row.value)) delete next[row.key]; else next[row.key] = text
      return next
    })
    setResets(prev => prev.filter(k => k !== row.key))
    setStatus(null)
  }

  function removeValue(row: Row) {
    setEdits(prev => { const next = { ...prev }; delete next[row.key]; return next })
    setResets(prev => (prev.includes(row.key) ? prev : [...prev, row.key]))
    setStatus(null)
    setFresh(prev => ({ ...prev, [row.key]: (prev[row.key] ?? 0) + 1 }))
  }

  function decide(keys: string[], revoke: boolean) {
    const what = keys.map(labelOf).join(', ')
    setAccepting(true)
    if (!revoke) setAccepted({ text: 'Waiting for Touch ID on the Mac…', kind: 'ok' })
    post<Described>('api/gates/accept', { keys, revoke }).then(d => {
      setDescribed(d)
      setAccepted(revoke
        ? { text: `Took back ${what} for this project`, kind: 'ok' }
        : { text: `Accepted ${what} for this project`, kind: 'ok', undo: keys })
    }, (e: Error) => {
      setAccepted({ text: 'Not accepted: ' + e.message, kind: 'bad' })
      get<Described>('api/settings').then(setDescribed, () => {})
    }).finally(() => setAccepting(false))
  }

  function discard() {
    setEdits({}); setResets([]); setStatus(null); setEpoch(e => e + 1)
  }

  function save() {
    const n = count
    if (!n) return
    setSaving(true)
    post<Described>('api/settings', { scope, set: edits, reset: resets }).then(d => {
      setDescribed(d); setEdits({}); setResets([]); setEpoch(e => e + 1)
      setStatus({ text: `Saved ${plural(n)} ${scope === 'user' ? 'for all projects.' : 'for this project.'}`, kind: 'ok' })
    }, (e: Error) => {
      // not confirmed: show the saved values again
      if (e.message.includes('nothing changed')) {
        discard()
        get<Described>('api/settings').then(setDescribed, () => {})
      }
      setStatus({ text: 'Not saved: ' + e.message, kind: 'bad' })
    }).finally(() => setSaving(false))
  }

  /** Where a value is set, what is not saved, and "Remove the value". */
  function source(row: Row): ReactNode {
    const ro = row.readonly || remote
    const resetting = resets.includes(row.key)
    const overridden = (scope === 'user' ? row.user : row.project) !== null
    return (
      <div className={s.src}>
        {resetting
          ? <Badge tone="warn">override removed on save</Badge>
          : row.pending ? <Badge tone="warn">{sourceText(row)}</Badge> : <span>{sourceText(row)}</span>}
        {row.key in edits && <Badge tone="accent">changed, not saved</Badge>}
        {!ro && overridden && !resetting && <Button variant="quiet" size="s" onClick={() => removeValue(row)}>Remove the value</Button>}
      </div>
    )
  }

  function control(row: Row, ro: boolean, label: string): ReactNode {
    const value = shown(row)
    if (row.kind === 'bool') {
      return ro
        ? <Badge tone={value === 'on' ? 'ok' : 'neutral'}>{value}</Badge>
        : <Toggle checked={value === 'on'} onChange={on => setEdit(row, on ? 'on' : 'off')} label={<><span className={s.vh}>{label}: </span>{value === 'on' ? 'On' : 'Off'}</>} />
    }
    if (row.choices) {
      return <Segmented label={label} value={value} disabled={ro} options={row.choices.map(c => ({ value: c, label: CHOICE_LABELS[c] ?? c }))} onChange={v => setEdit(row, v)} />
    }
    return (
      <div className={s.wide}>
        <TextField
          key={`${row.key}:${epoch}:${fresh[row.key] ?? 0}`}
          aria-label={label}
          mono={row.kind === 'int' || row.kind === 'list'}
          type={row.kind === 'int' ? 'number' : 'text'}
          min={row.kind === 'int' ? 0 : undefined}
          step={row.kind === 'int' ? 1 : undefined}
          placeholder={row.kind === 'list' ? 'none (comma-separated)' : undefined}
          defaultValue={value}
          disabled={ro}
          onChange={e => setEdit(row, e.target.value.trim())}
          onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }}
        />
      </div>
    )
  }

  function setting(row: Row): ReactNode {
    const label = LABELS[row.key] || row.key
    const full = row.comment ? plainHelp(row.comment) : ''
    const short = firstSentence(full)
    return (
      <div key={row.key} className={s.set}>
        <div>
          <div>{label}</div>
          {short && <p className={s.dim}>{short}</p>}
          {full !== short && <details><summary>More</summary><p className={s.dim}>{full}</p></details>}
          {row.pending && <p className={s.dim}>This project asks for {valueText(row, row.pending_value ?? '')}. Waiting for your yes.</p>}
          {names && <code className={s.key}>{row.key}</code>}
        </div>
        <div className={s.ctl}>
          {control(row, row.readonly || remote, label)}
          {source(row)}
        </div>
      </div>
    )
  }

  function settingsOf(g: Gate): ReactNode {
    const prefix = `gates.${g.id}.`
    const own = rows.filter(r => r.key.startsWith(prefix) && r.key !== `${prefix}mode`)
    if (!own.length) return null
    const lists = SETTINGS[g.id] ?? { common: [], rare: [] }
    const listed = (keys: string[]) => keys.map(k => byKey.get(prefix + k)).filter((r): r is Row => !!r)
    const caps = own.filter(r => r.key.startsWith(`${prefix}cap.`))
    const rare = listed(lists.rare)
    const common = [...listed(lists.common), ...own.filter(r => !caps.includes(r) && !lists.common.some(k => prefix + k === r.key) && !lists.rare.some(k => prefix + k === r.key))]
    return (
      <div className={s.fold}>
        <CollapsibleSection title={`${own.length} setting${own.length === 1 ? '' : 's'}`} defaultOpen={false} storageKey={`orchestra-gates:${g.id}`}>
          <div>
            {common.map(setting)}
            {caps.length > 0 && (
              <CollapsibleSection title={`Most jobs of each kind, 0 = automatic (${caps.length})`} defaultOpen={false} storageKey={`orchestra-gates:${g.id}:caps`}>
                <div>{caps.map(setting)}</div>
              </CollapsibleSection>
            )}
            {rare.length > 0 && (
              <CollapsibleSection title={`Rarely used (${rare.length})`} defaultOpen={false} storageKey={`orchestra-gates:${g.id}:rare`}>
                <div>{rare.map(setting)}</div>
              </CollapsibleSection>
            )}
          </div>
        </CollapsibleSection>
      </div>
    )
  }

  function gateRow(g: Gate): ReactNode {
    const prefix = `gates.${g.id}.`
    const mode = byKey.get(`${prefix}mode`)
    const value = mode ? shown(mode) : ''
    const at = ['off', 'warn', 'ask', 'enforce'].indexOf(value)
    const changed = [...Object.keys(edits), ...resets].some(k => k.startsWith(prefix))
    const noTimes = g.id === 'automation' && !read(`${prefix}windows`) && !read(`${prefix}quiet_hours`) && read(`${prefix}weekdays_only`) !== 'on'
    return (
      <article key={g.id} className={s.gate} data-mode={value}>
        <div className={s.head}>
          <h3>{g.name}{g.also && <span className={s.faint}> ({g.also})</span>}</h3>
          <p className={s.dim}>{g.decides}</p>
          {!g.built && <Badge>not built yet</Badge>}
          {at >= 0 && <p className={s.now} data-mode={value}>{g.now(read)[at]}</p>}
          {noTimes && <p className={s.dim}>No times are set, so it does nothing yet.</p>}
          {g.id === 'plan_limit' && planFresh === false && <Badge tone="warn">no fresh reading</Badge>}
          {mode && source(mode)}
          {changed && mode && !(mode.key in edits) && <Badge tone="accent">changed, not saved</Badge>}
          {names && mode && <code className={s.key}>{mode.key}</code>}
        </div>
        {mode && (
          <div className={s.mode}>
            <Segmented
              label={`${g.name} mode`}
              value={value}
              disabled={mode.readonly || remote}
              options={(mode.choices ?? ['off', 'warn', 'ask', 'enforce']).map(c => ({ value: c, label: MODE_LABELS[c] ?? c, tone: MODE_TONES[c] }))}
              onChange={v => setEdit(mode, v)}
            />
          </div>
        )}
        {g.opens && (value === 'off' || value === 'warn') && <p className={s.opens}>{g.opens}</p>}
        {g.id === 'budget' && <ReleaseCost key={epoch} chosen={Number(read('gates.budget.release_cap_usd'))} />}
        {settingsOf(g)}
      </article>
    )
  }

  const barStatus: { text: string; kind: 'neutral' | 'ok' | 'bad' } = saving
    ? { text: 'Saving. Loosening a gate waits for Touch ID on the Mac…', kind: 'neutral' }
    : status ?? { text: `${plural(count)}, not saved`, kind: 'neutral' }
  const scopeOptions = [{ value: 'user', label: 'All projects' }, ...(described?.scopes.project ? [{ value: 'project', label: thisProject }] : [])]
  const modes = GATES.map(g => byKey.get(`gates.${g.id}.mode`)).filter((r): r is Row => !!r).map(shown)
  const inMode = (m: string) => modes.filter(v => v === m).length
  const moreOn = GATES.filter(g => !FRONT.includes(g.id))
    .map(g => byKey.get(`gates.${g.id}.mode`)).filter((r): r is Row => !!r && shown(r) !== 'off').length
  // Every setting the server marks as waiting; a phone is shown the gates' asks only.
  const pending = (described?.settings ?? []).filter(r => r.pending && (!remote || r.key.startsWith('gates.')))
  const acceptable = pending.filter(r => r.key !== ACCEPTED_LIST)
  /** The line under a waiting setting, on the Mac. */
  const meaning = (key: string) => key === ACCEPTED_LIST ? ACCEPTED_LIST_TEXT : MEANINGS[key] ?? (named(key) ? '' : 'No description yet')
  const open = yeses?.approvals.filter(y => y.open).length ?? 0
  const tiles = [
    { label: 'Block', n: inMode('enforce'), tone: s.block },
    { label: 'Stop and ask', n: inMode('ask'), tone: s.ask },
    { label: 'Only warn', n: inMode('warn'), tone: s.warn },
    { label: 'Off', n: inMode('off'), tone: '' },
    { label: 'Waiting for your yes', n: pending.length, tone: s.waiting },
  ]

  return (
    <>
      <PageHeader title="Gates" />
      <div className={s.screen}>
        <p className={s.dim}>What Orchestra stops, asks about or only notes.</p>
        {loadError && <Banner tone="bad">{loadError}</Banner>}
        {!described && !loadError && <Progress label="Loading…" />}
        {described && (
          <>
            {remote && <Banner tone="warn">Read only here. Change gates on your Mac.</Banner>}
            <AutonomousGates />
            {(pending.length > 0 || accepted) && (
              <Card className={s.pend}>
                {pending.length > 0 && (
                  <strong>This project asks to loosen {pending.length} setting{pending.length === 1 ? '' : 's'}. Nothing changes until you say yes.</strong>
                )}
                {pending.map(r => (
                  <div key={r.key} className={s.askRow}>
                    <div>
                      <span><strong>{askName(r.key)}</strong>: {valueText(r, asText(r.kind, r.value))} → {valueText(r, r.pending_value ?? '')}</span>
                      {!remote && meaning(r.key) && <p className={s.dim}>{meaning(r.key)}</p>}
                    </div>
                    {!remote && r.key !== ACCEPTED_LIST && <Button size="s" disabled={accepting} onClick={() => decide([r.key], false)}>Accept for this project</Button>}
                  </div>
                ))}
                {!remote && acceptable.length >= 2 && (
                  <div className={s.row}>
                    <Button variant="quiet" size="s" disabled={accepting} onClick={() => decide(acceptable.map(r => r.key), false)}>Accept all</Button>
                  </div>
                )}
                {accepted && (
                  <div className={s.row} role="status">
                    {accepted.kind === 'bad' ? <Banner tone="bad">{accepted.text}</Banner> : <Badge tone="ok">{accepted.text}</Badge>}
                    {accepted.undo && !remote && <Button variant="quiet" size="s" disabled={accepting} onClick={() => decide(accepted.undo!, true)}>Undo</Button>}
                  </div>
                )}
              </Card>
            )}
            <div className={s.sum}>
              {tiles.map(t => (
                <div key={t.label} className={`${s.tile} ${t.tone}`}><b>{t.n}</b><span>{t.label}</span></div>
              ))}
            </div>
            <div className={s.body}>
              <div className={s.tools}>
                {!remote ? (
                  <div className={s.row}>
                    <span>Save to</span>
                    <Segmented label="Save to" value={scope} options={scopeOptions} onChange={v => { setScope(v as Scope); setResets([]); setStatus(null) }} />
                  </div>
                ) : <span />}
                <Toggle checked={names} onChange={setNames} label="Show setting names and file" />
              </div>
              {names && !remote && (
                <p className={s.key}>Saving to {scope === 'user' ? described.scopes.user : described.scopes.project}{scope === 'project' ? ' (wins over all projects)' : ''}</p>
              )}
              <div className={s.list}>{FRONT.map(id => GATES.find(g => g.id === id)!).map(gateRow)}</div>
              <CollapsibleSection title={`More gates · ${moreOn} on`} defaultOpen={false} storageKey="orchestra-gates:more">
                <div>
                  {GROUPS.map(group => (
                    <section key={group.title} className={s.group}>
                      <h2>{group.title}</h2>
                      <div className={s.list}>{GATES.filter(g => group.gates.includes(g.id)).map(gateRow)}</div>
                    </section>
                  ))}
                </div>
              </CollapsibleSection>
              {!remote && (count > 0 || saving) && (
                <ActionBar status={barStatus.text} tone={barStatus.kind}>
                  <Button disabled={count === 0 || saving} onClick={discard}>Discard changes</Button>
                  <Button variant="primary" busy={saving} disabled={count === 0 || saving} onClick={save}>
                    {count ? `Save ${plural(count)}` : 'Save'}
                  </Button>
                </ActionBar>
              )}
              {!remote && count === 0 && !saving && status && (
                <div role="status">{status.kind === 'bad' ? <Banner tone="bad">{status.text}</Banner> : <Badge tone={status.kind}>{status.text}</Badge>}</div>
              )}
            </div>
            <Card className={s.record}>
              <CollapsibleSection title={`Your yeses${open ? ` · ${open} open` : ''}`} defaultOpen={false} storageKey="orchestra-gates:yeses">
                {remote && <span>Approvals are only shown on the Mac.</span>}
                {!remote && <p className={s.dim}>Approvals you gave to single gate calls.</p>}
                {!remote && yesError && <Banner tone="bad">{yesError}</Banner>}
                {!remote && !yesError && yeses === null && <Progress label="Loading…" />}
                {!remote && yeses !== null && yeses.approvals.length === 0 && <span>No yes recorded yet.</span>}
                {!remote && yeses?.approvals.map(y => (
                  <div key={y.n} className={s.log}>
                    <span className={s.dim}>{shortTime(y.t)}</span>
                    <span>Gate call <Mono>{y.call}</Mono></span>
                    <Badge tone={y.open ? 'accent' : 'neutral'}>{y.open ? `open, ${y.scope}` : y.withdrawn ? 'withdrawn' : 'used up'}</Badge>
                    {y.open && <Button variant="quiet" size="s" onClick={() => withdraw(y.n)}>Withdraw</Button>}
                    <span className={s.dim}>
                      From {y.how}, session <Mono>{y.session.slice(0, 8) || 'unknown'}</Mono>.{' '}
                      {y.used.length ? `Used ${y.used.length} time${y.used.length === 1 ? '' : 's'}, last ${shortTime(y.used[y.used.length - 1].t)}.` : 'Not used.'}
                    </span>
                  </div>
                ))}
                {!remote && yeses?.events.map((e, i) => (
                  <div key={`${e.t}:${i}`} className={s.log}>
                    <span className={s.dim}>{shortTime(e.t)}</span>
                    <span>{e.text}</span>
                  </div>
                ))}
              </CollapsibleSection>
            </Card>
            <Card className={s.record}>
              <CollapsibleSection title="Recent decisions · last 50" defaultOpen={false} storageKey="orchestra-gates:decisions">
                {remote && <span>Decisions are only shown on the Mac.</span>}
                {!remote && logError && <Banner tone="bad">{logError}</Banner>}
                {!remote && !logError && entries === null && <Progress label="Loading…" />}
                {!remote && entries !== null && entries.length === 0 && <span>No decisions yet.</span>}
                {!remote && entries !== null && entries.map((e, i) => (
                  <div key={`${e.t}:${i}`} className={s.log}>
                    <span className={s.dim}>{shortTime(e.t)}</span>
                    <span>{GATES.find(g => g.id === e.gate)?.name ?? e.gate}</span>
                    <Badge tone={ACTION_TONES[e.action] ?? 'neutral'}>{e.action}</Badge>
                    <span title={e.subject}><Mono>{cut(e.subject, 60)}</Mono></span>
                    <span className={s.dim}>{e.reason}</span>
                  </div>
                ))}
              </CollapsibleSection>
            </Card>
          </>
        )}
      </div>
    </>
  )
}
