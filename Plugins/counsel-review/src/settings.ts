// The settings pane's data and edits, from what `counsel.py settings --all` prints. Pure: no `$`.

/** One setting, as `counsel.py settings --all` describes it. */
export type Row = {
  key: string
  kind: 'choice' | 'list'
  value: string | string[]
  default: string | string[]
  /** Whether settings.toml sets it (so Reset has something to drop). */
  set: boolean
  options: string[] | null
}

export type Skill = { name: string; applies: string; local: boolean; file_enabled: boolean; on: boolean }

export type Described = { file: string; settings: Row[]; skills: Skill[]; skills_off_set: boolean }

/** What the person has changed in the pane and not saved yet. */
export type Draft = {
  /** Setting → the text picked or typed. */
  edits: Record<string, string>
  resets: string[]
  /** Review skill → on or off, where changed. */
  skills: Record<string, boolean>
  note: string
}

const LABELS: Record<string, string> = {
  mode: 'Mode',
  routine: 'Routine',
  output: 'Output',
  hunter_model: 'Hunter model',
  reviewer_model: 'Reviewer model',
  gitlab_hosts: 'GitLab hosts',
}

const OPTION_LABELS: Record<string, string> = {
  self: 'Self: my branch',
  peer: "Peer: someone's PR/MR",
  session: 'Session: in the chat',
  md: 'Markdown file',
  pr: 'PR/MR comments (asks first)',
  inherit: "inherit: this session's model",
}

export const GROUPS: { title: string; keys: string[]; note: string }[] = [
  { title: 'Defaults', keys: ['mode', 'routine', 'output'], note: 'What a bare /counsel-review and /cr setup start with.' },
  { title: 'Models', keys: ['hunter_model', 'reviewer_model'], note: 'The hunter picks the skills; one reviewer runs per skill.' },
  { title: 'GitLab', keys: ['gitlab_hosts'], note: 'Self-hosted GitLab servers, comma-separated. gitlab.com needs no entry.' },
]

export function label(key: string): string {
  return LABELS[key] ?? key
}

export function options(row: Row, current: string): { value: string; label: string }[] {
  return [...new Set([current, ...(row.options ?? [])])].map(value => ({ value, label: OPTION_LABELS[value] ?? value }))
}

export function asText(value: string | string[]): string {
  return Array.isArray(value) ? value.join(', ') : value
}

export function shown(row: Row, draft: Draft): string {
  return draft.edits[row.key] ?? asText(row.value)
}

/** Records a change; one back to the value in force is no change at all. */
export function edit(draft: Draft, row: Row, text: string): Draft {
  const edits = { ...draft.edits }
  if (text === asText(row.value)) delete edits[row.key]
  else edits[row.key] = text
  return { ...draft, edits, resets: draft.resets.filter(k => k !== row.key), note: '' }
}

export function reset(draft: Draft, key: string): Draft {
  const edits = { ...draft.edits }
  delete edits[key]
  const skills = key === 'skills_off' ? {} : draft.skills
  return { ...draft, edits, skills, resets: draft.resets.includes(key) ? draft.resets : [...draft.resets, key], note: '' }
}

export function skillOn(skill: Skill, draft: Draft): boolean {
  if (draft.resets.includes('skills_off')) return skill.file_enabled
  return draft.skills[skill.name] ?? skill.on
}

export function toggleSkill(draft: Draft, skill: Skill, on: boolean): Draft {
  const skills = { ...draft.skills }
  if (on === skill.on) delete skills[skill.name]
  else skills[skill.name] = on
  return { ...draft, skills, resets: draft.resets.filter(k => k !== 'skills_off'), note: '' }
}

export function pending(draft: Draft): number {
  return Object.keys(draft.edits).length + draft.resets.length + Object.keys(draft.skills).length
}

/** The `counsel.py` arguments that save the draft; the skill switches become one skills_off list. */
export function saveArgs(draft: Draft, skills: readonly Skill[]): string[] {
  const args = ['settings', ...Object.entries(draft.edits).flatMap(([k, v]) => ['--set', `${k}=${v}`])]
  if (Object.keys(draft.skills).length > 0) {
    const off = skills.filter(s => s.file_enabled && !skillOn(s, draft)).map(s => s.name)
    args.push('--set', `skills_off=${off.join(', ')}`)
  }
  return [...args, ...draft.resets.flatMap(k => ['--reset', k])]
}

export function newDraft(): Draft {
  return { edits: {}, resets: [], skills: {}, note: '' }
}
