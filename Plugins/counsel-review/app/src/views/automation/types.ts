/** A policy as /api/auto answers it (counsel_core/auto.py DEFAULTS, plus `problems`). */
export interface Policy {
  name: string
  title: string
  on: boolean
  repos: string[]
  authors: string[]
  skip_drafts: boolean
  routine: string
  copy: string
  keep_clone: boolean
  folder: string
  post_min_level: string
  max_comments: number | ''
  include_fixes: boolean
  approve_when: string
  request_changes_on: string
  review_again: string[]
  daily_limit: number | ''
  mode: string
  comments: string
  comment_length: string
  comment_human: number
  comment_guidance: string
  sign: string
  signature: string
  problems?: string[]
}

export interface LogEntry {
  at?: number
  event: string
  policy?: string
  key?: string
  url?: string
  title?: string
  again?: string
  mode?: string
  run_id?: string
  why?: string
  decision?: string
  comments?: number
  merged?: number
  link?: string
}

export interface AutoState {
  policies: (Policy & { problems: string[] })[]
  daily_limit: number
  started_today: number
  running: { key?: string } | null
  log: LogEntry[]
  routines: string[]
  claude: { ok: boolean; why: string } | null
  defaults: Policy
  signature_default: string
}

export interface Person { host: string; login: string; name?: string; email?: string }
export interface PeopleAnswer { people: Person[]; errors: string[] }

/** What the form changes in the draft. */
export type Patch = (changes: Partial<Policy>) => void
