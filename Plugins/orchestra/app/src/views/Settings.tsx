import { useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { ActionBar, Badge, Banner, Button, Card, CollapsibleSection, Grid, modelName, Mono, PageHeader, Progress, Select, Stack, StatCard, TextField, Toggle } from '@ink/react'
import { get, post } from '../api'
import { Autonomous } from '../marked'
import { useUnit } from '../unit'

type Row = {
  key: string
  kind: 'bool' | 'int' | 'list' | 'str'
  value: unknown
  default: unknown
  source: string
  user: unknown
  project: unknown
  readonly: boolean
  comment?: string
  choices?: string[]
  /** The choices of a model setting, with their names. */
  options?: { value: string; label: string }[]
}
type Described = {
  scopes: { user: string; project: string | null }
  environment: string | null
  settings: Row[]
  remote: boolean
  problems?: string[]
}
type Price = { input: string; output: string; cache_read: string | null } | null
type Proposal = {
  family: string
  proposed: string
  current_name: string
  proposed_name: string
  current_price: Price
  proposed_price: Price
  version: { needed: string | null; installed: string | null; ok: boolean | null }
  pins: { where: string; model: string; name: string }[]
}
type ModelsState = {
  enabled: boolean
  checked_at: number | null
  ok: boolean | null
  error: string | null
  proposals: Proposal[]
  undo: { family: string; previous_name: string }[]
}
type Scope = 'user' | 'project'
type Status = { text: string; kind: 'ok' | 'bad' } | null

const GROUPS: { title: string; test: (k: string) => boolean }[] = [
  { title: 'Switches', test: k => k === 'enabled' || k === 'digest.enabled' || k === 'gatekeeper.enabled' },
  { title: 'Read gate', test: k => k.startsWith('gate.') },
  { title: 'Digest', test: k => k.startsWith('digest.') || k === 'read_directly' },
  { title: 'Output filter', test: k => k.startsWith('filter.') },
  { title: 'Playbook', test: k => k.startsWith('playbook.') },
  { title: 'Conductor', test: k => k.startsWith('conduct.') },
  { title: 'Compact at', test: k => k.startsWith('nest.compact_tokens.') },
  { title: 'Phone', test: k => k.startsWith('app.') },
  { title: 'Status line names', test: k => k.startsWith('roles.') },
  { title: 'Display', test: k => k.startsWith('display.') },
  { title: 'Gates', test: k => k.startsWith('gates.') },
  { title: 'Models', test: k => k.startsWith('models.') },
  { title: 'Tuning', test: () => true },
]

const LABELS: Record<string, string> = {
  enabled: 'Orchestra', 'digest.enabled': 'Digest', 'gatekeeper.enabled': 'Gatekeeper',
  'gate.read_min_bytes': 'Stop whole reads over (bytes)', 'gate.quiet_start_reads': 'Stay quiet for the first (reads)',
  'digest.min_file_lines': 'Offer Digest from (lines)', 'digest.reader_model': 'Reader model', 'digest.step_up_model': 'Step-up model',
  'digest.cache_max_mb': 'Cache limit (MB)', 'digest.reread_limit': 'Mark "read directly" after (re-reads)', read_directly: 'Always read directly',
  'filter.noisy_commands': 'Noisy commands', 'filter.min_output_lines': 'Filter output from (lines)', 'filter.log_max_mb': 'Saved logs limit (MB)',
  'playbook.inventory_model': 'Inventory model', 'playbook.draft_model': 'Draft model', 'playbook.max_fix_rounds': 'Fix rounds', 'playbook.max_usd': 'Budget per run (dollars, 0 = none)',
  'playbook.confirm_step_up': 'Ask before the step-up',
  'playbook.max_reviews': 'Reviews', 'playbook.check_timeout_s': 'Stop a check command after (s)', 'playbook.check_wait_s': 'Wait for a check per call (s)',
  'playbook.test_break_draft': 'Break drafts (testing only)', 'tune.min_runs': 'Runs before tuning',
  'conduct.unit': 'One session per', 'conduct.title_pattern': 'Session title pattern', 'conduct.keep_finished': 'Keep finished sessions',
  'conduct.conductor_does_no_work': 'Conductor does no work', 'conduct.merge_without_asking': 'Merge without asking',
  'conduct.start_next_without_asking': 'Start the next unit without asking',
  'conduct.pr_per': 'One pull request per', 'conduct.pr_base': 'Release base branch', 'conduct.pr_footer': 'Pull request footer',
  'conduct.commit_trailers': 'Commit trailers', 'conduct.atlas_commit_to_base': 'Commit the atlas to the base branch',
  'conduct.release_artifact': 'File to attach to a release',
  'app.phone_access': 'Open on your phone', 'app.phone_port': 'Port', 'app.phone_stop': 'Stop everything from the phone',
  'roles.main': 'Main session', 'roles.reader': 'Reader', 'roles.deep_reader': 'Step-up reader', 'roles.inventory': 'Inventory',
  'roles.draft': 'Draft', 'roles.strong_draft': 'Stepped-up draft', 'roles.review': 'Review',
  'display.unit': 'Show costs as', 'display.period': 'Time unit of the charts',
  'models.check_weekly': 'Look for new models each week',
  'nest.compact_tokens.conductor': "Conductor (tokens, 0 = Claude's own)",
  'nest.compact_tokens.lead': "Lead (tokens, 0 = Claude's own)",
  'nest.compact_tokens.drafter': "Drafter session (tokens, 0 = Claude's own)",
}

const CHOICE_LABELS: Record<string, string> = {
  api: 'API (dollars)', usage: 'Usage (tokens and plan share)',
  release: 'Release', job: 'Job',
  year: 'Years', month: 'Months', day: 'Days', hour: 'Hours', run: 'Per run',
}

function asText(kind: Row['kind'], v: unknown): string {
  if (kind === 'bool') return v === true ? 'on' : 'off'
  if (kind === 'list') return Array.isArray(v) ? v.join(', ') : String(v)
  return String(v)
}

function sourceText(row: Row): string {
  const s = row.source
  if (s.startsWith('user')) return 'set for all projects'
  if (s.startsWith('project')) return 'set for this project'
  if (s.startsWith('environment')) return 'set by ' + s.slice(s.indexOf('(') + 1, -1)
  return 'default'
}

function plural(n: number): string {
  return `${n} change${n === 1 ? '' : 's'}`
}

function versionText({ needed, installed, ok }: Proposal['version']): string {
  if (needed === null) return 'The published pages name no minimum version.'
  if (ok === null) return 'Your Claude Code version could not be checked.'
  return ok ? `Your Claude Code ${installed} is new enough.` : `Update Claude Code to ${needed} or later first.`
}

/** One side of a proposal: the model's name and its prices. */
function ModelSide({ title, name, price }: { title: string; name: string; price: Price }) {
  const amount = (v: string | null | undefined) => (v ? `$${v}` : 'not known')
  return (
    <Stack gap={1}>
      <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{title}</span>
      <strong>{name}</strong>
      <span>Input: {amount(price?.input)}</span>
      <span>Output: {amount(price?.output)}</span>
      <span>Cache read: {amount(price?.cache_read)}</span>
    </Stack>
  )
}

/** A newer model, beside the one in use, with the person's two answers. */
function ProposalCard({ p, remote, busy, answer }: { p: Proposal; remote: boolean; busy: boolean; answer: (action: 'approve' | 'dismiss') => void }) {
  return (
    <Card title={`${p.proposed_name} is available`}>
      <Stack gap={3}>
        <Grid min="130px">
          <ModelSide title="Now" name={p.current_name} price={p.current_price} />
          <ModelSide title="New" name={p.proposed_name} price={p.proposed_price} />
        </Grid>
        <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>Prices per million tokens.</span>
        <span>{versionText(p.version)}</span>
        {p.pins.length === 0 ? <span>No pinned models here or in your settings.</span> : (
          <Stack gap={1}>
            <span>Stays as it is (pinned):</span>
            {p.pins.map(pin => <span key={pin.where} style={{ overflowWrap: 'anywhere' }}>{pin.name}: <Mono>{pin.where}</Mono></span>)}
          </Stack>
        )}
        <span>Moves this family in every plugin. With Orchestra or its mod off, agents run Claude Code's own latest model of their family without asking: the one case where a model changes without your yes.</span>
        {!remote && (
          <Stack row gap={2} wrap>
            <Button variant="primary" disabled={busy || p.version.ok === false} onClick={() => answer('approve')}>Use {p.proposed_name}</Button>
            <Button disabled={busy} onClick={() => answer('dismiss')}>Not now</Button>
          </Stack>
        )}
      </Stack>
    </Card>
  )
}

/** When new models were last looked for, "Check now", and what is newer than the approved ones, to approve or not.
 *  Nothing is switched without a click. */
function ModelCheck({ remote }: { remote: boolean }) {
  const [state, setState] = useState<ModelsState | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    get<ModelsState>('api/models').then(
      s => { if (live) setState(s) },
      (e: Error) => { if (live) setFailure('Could not read the model check: ' + e.message) },
    )
    return () => { live = false }
  }, [])

  function check() {
    setChecking(true)
    setFailure(null)
    post<ModelsState>('api/models/check', {})
      .then(setState, (e: Error) => setFailure('Could not check: ' + e.message))
      .finally(() => setChecking(false))
  }

  /** Sends the person's answer; the reply is the list as it is now. */
  function answer(path: string, body: Record<string, string>) {
    setBusy(true)
    setFailure(null)
    post<ModelsState>(path, body)
      .then(setState, (e: Error) => setFailure('Not changed: ' + e.message))
      .finally(() => setBusy(false))
  }

  return (
    <Stack gap={2}>
      <Stack row gap={2} align="center" wrap>
        {!remote && <Button size="s" busy={checking} disabled={checking} onClick={check}>Check now</Button>}
        {state && <span>{state.checked_at === null ? 'Not checked yet.' : `Last checked ${new Date(state.checked_at * 1000).toLocaleString()}.`}</span>}
      </Stack>
      {failure && <Banner tone="bad">{failure}</Banner>}
      {state?.error && <Banner tone="warn"><span style={{ overflowWrap: 'anywhere' }}>{state.error}</span></Banner>}
      {!remote && state && state.undo.length > 0 && (
        <Stack row gap={2} wrap>
          {state.undo.map(u => (
            <Button key={u.family} size="s" disabled={busy} onClick={() => answer('api/models/undo', { family: u.family })}>Go back to {u.previous_name}</Button>
          ))}
        </Stack>
      )}
      {state?.proposals.map(p => (
        <ProposalCard key={p.family} p={p} remote={remote} busy={busy} answer={action => answer(`api/models/${action}`, { family: p.family, model: p.proposed })} />
      ))}
      {state && state.checked_at !== null && state.proposals.length === 0 && <span>No newer model to propose.</span>}
    </Stack>
  )
}

/** Ends every phone's sign-in. Shown on the Mac only, beside the phone settings. */
function PhoneSignOut() {
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState<Status>(null)

  function signOut() {
    setBusy(true)
    setStatus(null)
    post('api/phone/signout', {})
      .then(
        () => setStatus({ text: 'All phones are signed out. The Home page shows the new code.', kind: 'ok' }),
        (e: Error) => setStatus({ text: 'Not confirmed: ' + e.message, kind: 'bad' }),
      )
      .finally(() => setBusy(false))
  }

  return (
    <Card>
      <Stack gap={2}>
        <span>Ends every phone's sign-in at once and changes the code. Each phone signs in again with the new code.</span>
        <Stack row gap={2} wrap>
          <Button variant="danger" busy={busy} disabled={busy} onClick={signOut}>Sign out all phones</Button>
        </Stack>
        {status && <Banner tone={status.kind}>{status.text}</Banner>}
      </Stack>
    </Card>
  )
}

export function Settings() {
  const { adopt } = useUnit()
  const thisProject = useContext(Autonomous).here ? 'This project · Autonomous' : 'This project'
  const [described, setDescribed] = useState<Described | null>(null)
  const [scope, setScope] = useState<Scope>('user')
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [resets, setResets] = useState<string[]>([])
  const [status, setStatus] = useState<Status>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // Bumped when the typed text must be dropped (saved, discarded, scope changed): the inputs start over from the values.
  const [epoch, setEpoch] = useState(0)
  // The same for one setting, when its edit is dropped by "Remove the value".
  const [fresh, setFresh] = useState<Record<string, number>>({})

  useEffect(() => {
    let live = true
    get<Described>('api/settings').then(
      d => { if (live) setDescribed(d) },
      (e: Error) => { if (live) setLoadError('Could not read the settings: ' + e.message) },
    )
    return () => { live = false }
  }, [])

  const remote = !!described?.remote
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

  function discard() {
    setEdits({}); setResets([]); setStatus(null); setEpoch(e => e + 1)
  }

  function save() {
    const n = count
    if (!n) return
    setSaving(true)
    post<Described>('api/settings', { scope, set: edits, reset: resets }).then(d => {
      setDescribed(d); setEdits({}); setResets([]); setEpoch(e => e + 1)
      adopt(d.settings.find(r => r.key === 'display.unit')?.value, d.settings.find(r => r.key === 'display.period')?.value) // the headers' switch follows what was saved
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

  function control(row: Row, ro: boolean): ReactNode {
    const label = LABELS[row.key] || row.key
    const value = shown(row)
    if (row.kind === 'bool') {
      return ro
        ? <span>{label}: <Badge tone={value === 'on' ? 'ok' : 'neutral'}>{value}</Badge></span>
        : <Toggle checked={value === 'on'} onChange={on => setEdit(row, on ? 'on' : 'off')} label={label} />
    }
    if (row.choices) {
      return <Select label={label} value={value} disabled={ro} options={row.choices.map(c => ({ value: c, label: CHOICE_LABELS[c] ?? c }))} onChange={e => setEdit(row, e.target.value)} />
    }
    if (row.options) {
      // an edit, or one scope's value, may be none of the choices: keep it selectable
      const options = row.options.some(o => o.value === value) ? row.options : [{ value, label: modelName(value) }, ...row.options]
      return <Select label={label} value={value} disabled={ro} options={options} onChange={e => setEdit(row, e.target.value)} />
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

  function line(row: Row) {
    const ro = row.readonly || remote
    const resetting = resets.includes(row.key)
    const changed = row.key in edits
    const overridden = (scope === 'user' ? row.user : row.project) !== null
    let badge: ReactNode
    if (row.readonly && !remote) badge = <Badge>informational: change it in the agent's file</Badge>
    else if (changed) badge = <Badge tone="accent">changed, not saved</Badge>
    else if (resetting) badge = <Badge tone="warn">override removed on save</Badge>
    else badge = <Badge>{sourceText(row)}</Badge>
    return (
      <Stack key={row.key} gap={2}>
        {control(row, ro)}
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
              {scope === 'user' ? 'Remove the all-projects value' : "Remove this project's value"}
            </Button>
          )}
        </Stack>
        {row.comment && <span style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{row.comment}</span>}
      </Stack>
    )
  }

  const barStatus: { text: string; kind: 'neutral' | 'ok' | 'bad' } | null = saving
    ? { text: 'Saving. Loosening a gate waits for Touch ID on the Mac…', kind: 'neutral' }
    : status ?? (count ? { text: `${plural(count)}, not saved`, kind: 'neutral' } : null)
  const scopeOptions = [{ value: 'user', label: 'All projects' }, ...(described?.scopes.project ? [{ value: 'project', label: thisProject }] : [])]
  const buckets = GROUPS.map(() => [] as Row[])
  described?.settings.forEach(r => { buckets[GROUPS.findIndex(g => g.test(r.key))].push(r) })

  return (
    <>
      <PageHeader title="Settings" />
      <Stack gap={4}>
        {loadError && <Banner tone="bad">{loadError}</Banner>}
        {described?.problems?.map(problem => <Banner key={problem} tone="warn"><span style={{ overflowWrap: 'anywhere' }}>{problem}</span></Banner>)}
        {!described && !loadError && <Progress label="Loading…" />}
        {described && (
          <>
            <Grid min="150px">
              <StatCard label="Orchestra" value={described.settings.find(r => r.key === 'enabled')?.value === false ? 'Off' : 'On'} />
              <StatCard label="Changed from default" value={<Mono>{described.settings.filter(r => r.source !== 'default').length}</Mono>} />
              <StatCard label="Saving to" value={scope === 'project' ? 'This project' : 'All projects'} />
            </Grid>
            {!remote && (
              <Select
                label="Save to"
                value={scope}
                options={scopeOptions}
                onChange={e => { setScope(e.target.value as Scope); setResets([]); setStatus(null) }}
                hint={<>Saving to <Mono>{scope === 'user' ? described.scopes.user : described.scopes.project}</Mono>{scope === 'project' ? ' (wins over all projects)' : ''}</>}
              />
            )}
            {remote && <span>Read only here. Change settings on your Mac.</span>}
            {described.environment && (
              <Banner tone="info">
                {described.environment} is set in the environment: it decides whether Orchestra is on for this session, whatever "Orchestra" says below.
              </Banner>
            )}
            {GROUPS.map((g, i) => buckets[i].length > 0 && (
              <CollapsibleSection key={g.title} title={g.title} count={buckets[i].length} storageKey={`orchestra-settings:${g.title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}>
                {g.title === 'Gates' ? (
                  <Banner tone="info">
                    <Stack row gap={2} align="center" wrap>
                      <span>Gates have their own page.</span>
                      <Button size="s" onClick={() => { location.hash = '#/gates' }}>Open Gates</Button>
                    </Stack>
                  </Banner>
                ) : (
                  <Stack gap={3}>
                    {g.title === 'Compact at' && (
                      <Banner tone="info">
                        Each role's session compacts a little before its number. Every session has its own, so two roles can
                        differ even in one folder on one model. A change reaches running sessions within seconds. A
                        CLAUDE_CODE_AUTO_COMPACT_WINDOW you set in the environment wins: these numbers then do nothing.
                        Otherwise they stand over your auto-compact setting in these sessions. Needs Orchestra's mod.
                      </Banner>
                    )}
                    <Card>
                      <Stack gap={5}>{buckets[i].map(line)}</Stack>
                    </Card>
                    {g.title === 'Phone' && !remote && <PhoneSignOut />}
                    {g.title === 'Models' && <ModelCheck remote={remote} />}
                  </Stack>
                )}
              </CollapsibleSection>
            ))}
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
