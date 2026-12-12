// The settings pane's data and edits, from what `orchestra.py settings` prints. Pure: no `$`.

export type Kind = 'bool' | 'int' | 'list' | 'str'
export type Scope = 'user' | 'project'
type Value = boolean | number | string | string[]

/** One setting, as `orchestra.py settings` describes it. */
export type Row = {
  key: string
  kind: Kind
  value: Value
  default: Value
  /** default, user (<path>), project (<path>) or environment (ORCHESTRA=...) */
  source: string
  /** The override in each scope's file, or null when that file leaves it out. */
  user: Value | null
  project: Value | null
  readonly: boolean
  comment: string
}

export type Described = {
  scopes: { user: string; project: string | null }
  environment: string | null
  settings: Row[]
}

/** What the person has changed in the pane and not saved yet. */
export type Draft = {
  scope: Scope
  /** Setting → the text typed or picked. */
  edits: Record<string, string>
  resets: string[]
  note: string
}

export const SCOPE_OPTIONS = [
  { value: 'user', label: 'All projects' },
  { value: 'project', label: 'This project' },
]

export const BOOL_OPTIONS = [
  { value: 'on', label: 'On' },
  { value: 'off', label: 'Off' },
]

const MODELS = ['claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5', 'claude-fable-5-2']

const GROUPS: { title: string; test: (key: string) => boolean }[] = [
  { title: 'Switches', test: k => k === 'enabled' || k === 'digest.enabled' || k === 'gatekeeper.enabled' },
  { title: 'Read gate', test: k => k.startsWith('gate.') },
  { title: 'Digest', test: k => k.startsWith('digest.') || k === 'read_directly' },
  { title: 'Output filter', test: k => k.startsWith('filter.') },
  { title: 'Playbook', test: k => k.startsWith('playbook.') },
  { title: 'Status line names', test: k => k.startsWith('roles.') },
  { title: 'Tuning', test: () => true },
]

const LABELS: Record<string, string> = {
  enabled: 'Orchestra',
  'digest.enabled': 'Digest',
  'gatekeeper.enabled': 'Gatekeeper',
  'gate.read_min_bytes': 'Stop whole reads over (bytes)',
  'gate.quiet_start_reads': 'Stay quiet for the first (reads)',
  'digest.min_file_lines': 'Offer Digest from (lines)',
  'digest.reader_model': 'Reader model',
  'digest.step_up_model': 'Step-up model',
  'digest.cache_max_mb': 'Cache limit (MB)',
  'digest.reread_limit': 'Mark "read directly" after (re-reads)',
  read_directly: 'Always read directly',
  'filter.noisy_commands': 'Noisy commands',
  'filter.min_output_lines': 'Filter output from (lines)',
  'filter.log_max_mb': 'Saved logs limit (MB)',
  'playbook.inventory_model': 'Inventory model',
  'playbook.draft_model': 'Draft model',
  'playbook.max_fix_rounds': 'Fix rounds',
  'playbook.max_reviews': 'Reviews',
  'playbook.test_break_draft': 'Break drafts (testing only)',
  'tune.min_runs': 'Runs before tuning',
  'roles.main': 'Main session',
  'roles.reader': 'Reader',
  'roles.deep_reader': 'Step-up reader',
  'roles.inventory': 'Inventory',
  'roles.draft': 'Draft',
  'roles.strong_draft': 'Stepped-up draft',
  'roles.review': 'Review',
}

export function label(key: string): string {
  return LABELS[key] ?? key
}

/** The settings in their groups, in the file's order within each. */
export function grouped(rows: readonly Row[]): { title: string; rows: Row[] }[] {
  const out = GROUPS.map(g => ({ title: g.title, rows: [] as Row[] }))
  for (const row of rows) {
    const at = GROUPS.findIndex(g => g.test(row.key))
    out[at]?.rows.push(row)
  }
  return out.filter(g => g.rows.length > 0)
}

/** A value as the pane shows and edits it. */
export function asText(kind: Kind, value: Value): string {
  if (kind === 'bool') return value === true ? 'on' : 'off'
  if (kind === 'list') return Array.isArray(value) ? value.join(', ') : String(value)
  return String(value)
}

export function isModel(row: Row): boolean {
  return row.key.endsWith('_model')
}

/** The model choices, with the value in force first kept even when it is not one of the usual ones. */
export function modelOptions(current: string): { value: string }[] {
  return [...new Set([current, ...MODELS])].map(value => ({ value }))
}

/** What the field shows: the person's unsaved text, else the value in force. */
export function shown(row: Row, draft: Draft): string {
  return draft.edits[row.key] ?? asText(row.kind, row.value)
}

/** Records a change; one back to the value in force is no change at all. */
export function edit(draft: Draft, row: Row, text: string): Draft {
  const edits = { ...draft.edits }
  if (text === asText(row.kind, row.value)) delete edits[row.key]
  else edits[row.key] = text
  return { ...draft, edits, resets: draft.resets.filter(k => k !== row.key), note: '' }
}

/** Whether the chosen scope's file sets this one (so Reset has something to drop). */
export function overridden(row: Row, scope: Scope): boolean {
  return (scope === 'user' ? row.user : row.project) !== null
}

export function reset(draft: Draft, row: Row): Draft {
  const edits = { ...draft.edits }
  delete edits[row.key]
  const resets = draft.resets.includes(row.key) ? draft.resets : [...draft.resets, row.key]
  return { ...draft, edits, resets, note: '' }
}

/** Where the value in force comes from, in a few words. */
export function sourceText(row: Row): string {
  if (row.source.startsWith('user')) return 'set for all projects'
  if (row.source.startsWith('project')) return 'set for this project'
  if (row.source.startsWith('environment')) return `set by ${row.source.slice(row.source.indexOf('(') + 1, -1)}`
  return 'default'
}

export function pending(draft: Draft): number {
  return Object.keys(draft.edits).length + draft.resets.length
}

/** The `orchestra.py` arguments that save the draft. */
export function saveArgs(draft: Draft): string[] {
  return [
    'settings', '--scope', draft.scope,
    ...Object.entries(draft.edits).flatMap(([k, v]) => ['--set', `${k}=${v}`]),
    ...draft.resets.flatMap(k => ['--reset', k]),
  ]
}

export function newDraft(scope: Scope = 'user'): Draft {
  return { scope, edits: {}, resets: [], note: '' }
}
