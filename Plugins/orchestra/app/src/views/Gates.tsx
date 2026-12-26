import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { ActionBar, Badge, Banner, Button, Card, CollapsibleSection, Grid, Mono, PageHeader, Progress, Select, Stack, StatCard, TextField, Toggle } from '@ink/react'
import { get, post } from '../api'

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

const GATES: { id: string; name: string; built: boolean; decides: string }[] = [
  { id: 'question', name: 'Question', built: true, decides: "Where a session's questions go." },
  { id: 'destructive', name: 'Destructive', built: true, decides: 'Resets, deletes, force pushes and migrations.' },
  { id: 'config', name: 'Config', built: true, decides: 'Edits to CLAUDE.md, settings and memory.' },
  { id: 'outward', name: 'Outward', built: true, decides: 'Anything that leaves the machine.' },
  { id: 'resource', name: 'Resource', built: true, decides: 'How much heavy work the machine takes at once, across every session.' },
  { id: 'mr', name: 'MR', built: true, decides: 'Who may merge, and what must be true first.' },
  { id: 'budget', name: 'Budget', built: true, decides: 'Spend per run.' },
  { id: 'plan_limit', name: 'Plan-limit', built: true, decides: 'The 5-hour and weekly percent of your plan.' },
  { id: 'automation', name: 'Automation', built: true, decides: 'When an automated agent may run.' },
  { id: 'concurrency', name: 'Concurrency', built: true, decides: 'Sessions at once, and cleanup.' },
  { id: 'escalation', name: 'Escalation', built: true, decides: "When a run may step up to the session's model." },
  { id: 'fix_round', name: 'Fix-round', built: true, decides: 'How many fix rounds.' },
  { id: 'scope', name: 'Scope', built: true, decides: 'Growth past declared files or a size limit.' },
]

const MODE_LABELS: Record<string, string> = { off: 'Off', warn: 'Warn (log only)', ask: 'Ask (stop and ask)', enforce: 'Enforce (block)' }

const LABELS: Record<string, string> = {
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
  'gates.budget.at_cap': 'When the budget is spent',
  'gates.escalation.allow_step_up': 'Allow the step-up to the session\'s model', 'gates.escalation.max_step_ups': 'Most step-ups (0 or 1)',
  'gates.escalation.ask_above': 'Ask first before',
  'gates.fix_round.max_rounds': 'Most fix rounds (0 = the playbook limit)', 'gates.fix_round.at_limit': 'When the rounds are used up',
}

const CHOICE_LABELS: Record<string, string> = {
  conductor: 'Conductor', session: 'The session', digest: 'Digest', none: 'No one',
  allow: 'Allow', ask: 'Ask', deny: 'Deny', refuse: 'Refuse', wait: 'Wait',
  user: 'Only me', session_after_checks: 'The session, once CI is green', stop: 'Stop the run', finish_stage: 'Finish the stage, then stop', off: 'Off', report: 'Report them',
  never: 'Never', step_up: 'Step up to the stronger model',
}

const ACTION_TONES: Record<string, 'neutral' | 'warn' | 'accent' | 'bad'> = { allow: 'neutral', warn: 'warn', ask: 'accent', deny: 'bad' }

// A setting's plain name: the table above, else "<Gate> gate: mode" for a mode key, else the key itself.
function labelOf(key: string): string {
  if (LABELS[key]) return LABELS[key]
  const m = /^gates\.([a-z_]+)\.mode$/.exec(key)
  const gate = m && GATES.find(g => g.id === m[1])
  return gate ? `${gate.name} gate: mode` : key
}

// A value in words: a gate mode as its choice label ("Ask (stop and ask)"), anything else as it is.
function valueText(key: string, text: string): string {
  return key.endsWith('.mode') && MODE_LABELS[text] ? MODE_LABELS[text] : text
}

function asText(kind: Row['kind'], v: unknown): string {
  if (kind === 'bool') return v === true ? 'on' : 'off'
  if (kind === 'list') return Array.isArray(v) ? v.join(', ') : String(v)
  return String(v)
}

function sourceText(row: Row): string {
  const s = row.source
  if (row.pending) return 'waiting for your yes'
  if (s.startsWith('user')) return 'set for all projects'
  if (s.startsWith('project')) return 'set for this project'
  if (s.startsWith('environment')) return 'set by ' + s.slice(s.indexOf('(') + 1, -1)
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

export function Gates() {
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

  function decide(keys: string[], revoke: boolean) {
    const names = keys.map(labelOf).join(', ')
    setAccepting(true)
    post<Described>('api/gates/accept', { keys, revoke }).then(d => {
      setDescribed(d)
      setAccepted(revoke
        ? { text: `Took back ${names} for this project`, kind: 'ok' }
        : { text: `Accepted ${names} for this project`, kind: 'ok', undo: keys })
    }, (e: Error) => {
      setAccepted({ text: 'Not accepted: ' + e.message, kind: 'bad' })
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
      setStatus({ text: 'Not saved: ' + e.message, kind: 'bad' })
    }).finally(() => setSaving(false))
  }

  function control(row: Row, ro: boolean, label: string): ReactNode {
    const value = shown(row)
    if (row.kind === 'bool') {
      return ro
        ? <span>{label}: <Badge tone={value === 'on' ? 'ok' : 'neutral'}>{value}</Badge></span>
        : <Toggle checked={value === 'on'} onChange={on => setEdit(row, on ? 'on' : 'off')} label={label} />
    }
    if (row.choices) {
      const labels = row.key.endsWith('.mode') ? MODE_LABELS : CHOICE_LABELS
      return <Select label={label} value={value} disabled={ro} options={row.choices.map(c => ({ value: c, label: labels[c] ?? c }))} onChange={e => setEdit(row, e.target.value)} />
    }
    return (
      <TextField
        key={`${row.key}:${epoch}:${fresh[row.key] ?? 0}`}
        label={label}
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
    )
  }

  function line(row: Row, label: string) {
    const ro = row.readonly || remote
    const resetting = resets.includes(row.key)
    const changed = row.key in edits
    const overridden = (scope === 'user' ? row.user : row.project) !== null
    let badge: ReactNode
    if (changed) badge = <Badge tone="accent">changed, not saved</Badge>
    else if (resetting) badge = <Badge tone="warn">override removed on save</Badge>
    else badge = <Badge tone={row.pending ? 'warn' : 'neutral'}>{sourceText(row)}</Badge>
    return (
      <Stack key={row.key} gap={2}>
        {control(row, ro, label)}
        <Stack row gap={2} align="center" wrap>
          <Mono>{row.key}</Mono>
          {badge}
          {!ro && overridden && !resetting && (
            <Button
              variant="quiet"
              size="s"
              onClick={() => {
                setEdits(prev => { const next = { ...prev }; delete next[row.key]; return next })
                setResets(prev => (prev.includes(row.key) ? prev : [...prev, row.key]))
                setStatus(null)
                setFresh(prev => ({ ...prev, [row.key]: (prev[row.key] ?? 0) + 1 }))
              }}
            >
              Remove the value
            </Button>
          )}
        </Stack>
        {row.comment && <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{row.comment}</span>}
      </Stack>
    )
  }

  const barStatus: { text: string; kind: 'neutral' | 'ok' | 'bad' } | null =
    status ?? (count ? { text: `${plural(count)}, not saved`, kind: 'neutral' } : null)
  const scopeOptions = [{ value: 'user', label: 'All projects' }, ...(described?.scopes.project ? [{ value: 'project', label: 'This project' }] : [])]
  const rows = (described?.settings ?? []).filter(r => r.key.startsWith('gates.'))
  const modes = rows.filter(r => r.key.endsWith('.mode'))
  const on = modes.filter(r => r.value !== 'off').length
  const stops = modes.filter(r => r.value === 'ask' || r.value === 'enforce').length
  const pending = rows.filter(r => r.pending)

  return (
    <>
      <PageHeader title="Gates" />
      <Stack gap={4}>
        {loadError && <Banner tone="bad">{loadError}</Banner>}
        {!described && !loadError && <Progress label="Loading…" />}
        {described && (
          <>
            <Grid min="150px">
              <StatCard label="Gates on" value={<Mono>{on}</Mono>} />
              <StatCard label="Gates that stop and ask" value={<Mono>{stops}</Mono>} />
              <StatCard label="Waiting for your yes" value={<Mono>{pending.length}</Mono>} />
            </Grid>
            {pending.length > 0 && (
              <Banner tone="warn">
                <Stack gap={2}>
                  <span>A project file tried to loosen these gates. They stay as they are until you accept them.</span>
                  {pending.map(r => (
                    <Stack key={r.key} row gap={2} align="center" wrap>
                      <span><strong>{labelOf(r.key)}</strong>: this project asks for <Mono>{valueText(r.key, r.pending_value ?? '')}</Mono>, now <Mono>{valueText(r.key, asText(r.kind, r.value))}</Mono></span>
                      {!remote && <Button variant="quiet" size="s" disabled={accepting} onClick={() => decide([r.key], false)}>Accept for this project</Button>}
                    </Stack>
                  ))}
                  {!remote && pending.length >= 2 && (
                    <Stack row gap={2}>
                      <Button size="s" disabled={accepting} onClick={() => decide(pending.map(r => r.key), false)}>Accept all</Button>
                    </Stack>
                  )}
                </Stack>
              </Banner>
            )}
            {accepted && (
              <Stack row gap={2} align="center" wrap>
                <Badge tone={accepted.kind === 'ok' ? 'ok' : 'bad'}>{accepted.text}</Badge>
                {accepted.undo && !remote && <Button variant="quiet" size="s" disabled={accepting} onClick={() => decide(accepted.undo!, true)}>Undo</Button>}
              </Stack>
            )}
            {!remote && (
              <Select
                label="Save to"
                value={scope}
                options={scopeOptions}
                onChange={e => { setScope(e.target.value as Scope); setResets([]); setStatus(null) }}
                hint={<>Saving to <Mono>{scope === 'user' ? described.scopes.user : described.scopes.project}</Mono>{scope === 'project' ? ' (wins over all projects)' : ''}</>}
              />
            )}
            {remote && <span>Read only here. Change gates on your Mac.</span>}
            {GATES.map(g => {
              const mode = rows.find(r => r.key === `gates.${g.id}.mode`)
              const others = g.built ? rows.filter(r => r.key.startsWith(`gates.${g.id}.`) && r !== mode) : []
              return (
                <Card key={g.id}>
                  <Stack gap={3}>
                    <Stack row gap={2} align="center" wrap>
                      <strong>{g.name}</strong>
                      <Badge tone={g.built ? 'ok' : 'neutral'}>{g.built ? 'built' : 'not built yet'}</Badge>
                    </Stack>
                    <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{g.decides}</span>
                    {g.id === 'plan_limit' && planFresh === false && <Badge tone="warn">no fresh reading</Badge>}
                    {mode && line(mode, 'Mode')}
                    {others.length > 0 && (
                      <CollapsibleSection title="Details" count={others.length} defaultOpen={false} storageKey={`orchestra-gates:${g.id}`}>
                        <Stack gap={5}>{others.map(r => line(r, LABELS[r.key] || r.key))}</Stack>
                      </CollapsibleSection>
                    )}
                  </Stack>
                </Card>
              )
            })}
            <Card>
              <Stack gap={3}>
                <h2 style={{ margin: 0, fontSize: 'var(--ink-text-m)' }}>Your yeses</h2>
                {remote && <span>Approvals are only shown on the Mac.</span>}
                {!remote && yesError && <Banner tone="bad">{yesError}</Banner>}
                {!remote && !yesError && yeses === null && <Progress label="Loading…" />}
                {!remote && yeses !== null && yeses.approvals.length === 0 && <span>No yes recorded yet.</span>}
                {!remote && yeses?.approvals.map(y => (
                  <Stack key={y.n} gap={1}>
                    <Stack row gap={2} align="center" wrap>
                      <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{shortTime(y.t)}</span>
                      <span>Gate call <Mono>{y.call}</Mono></span>
                      <Badge tone={y.open ? 'accent' : 'neutral'}>{y.open ? `open, ${y.scope}` : y.withdrawn ? 'withdrawn' : 'used up'}</Badge>
                      {y.open && <Button variant="quiet" size="s" onClick={() => withdraw(y.n)}>Withdraw</Button>}
                    </Stack>
                    <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>
                      From {y.how}, session <Mono>{y.session.slice(0, 8) || 'unknown'}</Mono>.{' '}
                      {y.used.length ? `Used ${y.used.length} time${y.used.length === 1 ? '' : 's'}, last ${shortTime(y.used[y.used.length - 1].t)}.` : 'Not used.'}
                    </span>
                  </Stack>
                ))}
                {!remote && yeses?.events.map((e, i) => (
                  <Stack key={`${e.t}:${i}`} row gap={2} align="center" wrap>
                    <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{shortTime(e.t)}</span>
                    <span>{e.text}</span>
                  </Stack>
                ))}
              </Stack>
            </Card>
            <Card>
              <Stack gap={3}>
                <h2 style={{ margin: 0, fontSize: 'var(--ink-text-m)' }}>Recent decisions</h2>
                {remote && <span>Decisions are only shown on the Mac.</span>}
                {!remote && logError && <Banner tone="bad">{logError}</Banner>}
                {!remote && !logError && entries === null && <Progress label="Loading…" />}
                {!remote && entries !== null && entries.length === 0 && <span>No decisions yet.</span>}
                {!remote && entries !== null && entries.map((e, i) => (
                  <Stack key={`${e.t}:${i}`} row gap={2} align="center" wrap>
                    <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{shortTime(e.t)}</span>
                    <span>{e.gate}</span>
                    <Badge tone={ACTION_TONES[e.action] ?? 'neutral'}>{e.action}</Badge>
                    <span title={e.subject}><Mono>{cut(e.subject, 60)}</Mono></span>
                    <span>{e.reason}</span>
                  </Stack>
                ))}
              </Stack>
            </Card>
          </>
        )}
      </Stack>
      {described && !remote && (
        <ActionBar status={barStatus?.text} tone={barStatus?.kind ?? 'neutral'}>
          <Button disabled={count === 0 || saving} onClick={discard}>Discard changes</Button>
          <Button variant="primary" busy={saving} disabled={count === 0 || saving} onClick={save}>
            {count ? `Save ${plural(count)}` : 'Save'}
          </Button>
        </ActionBar>
      )}
    </>
  )
}
